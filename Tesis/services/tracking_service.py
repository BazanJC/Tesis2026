import glob
import logging
import math
import os
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from io import BytesIO
from typing import Dict, List
from xml.sax.saxutils import escape

import astroalign
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import sep
from astropy.stats import sigma_clipped_stats
from astropy.wcs import WCS, WcsError
from scipy.optimize import linear_sum_assignment
from scipy.spatial import KDTree
from astropy.io import fits
from astropy.time import Time
from photutils.aperture import (
    CircularAnnulus,
    CircularAperture,
    aperture_photometry,
)
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from services import light_curve_plot


logger = logging.getLogger(__name__)


# ============================================================
# NÚCLEO DEL SEGUIMIENTO (portado del notebook "Seguimiento ordenado")
# ============================================================
# Cada bloque indica el bloque del notebook del que proviene.
# Diferencias respecto al notebook (todas por rendimiento o robustez,
# sin cambiar el resultado numérico):
#   - Sin print() ni variables globales: todo entra por parámetros.
#   - geometry_score recibe el KDTree del frame ya construido y las
#     posiciones predichas ya calculadas (el notebook las reconstruía
#     para cada candidato de cada estrella).

FWHM_FACTOR = 2.3548      # FWHM = 2.3548 * sqrt(a*b)   (BLOQUE 6.1-A)
N_TOP_FWHM = 40
MIN_FUENTES_FWHM = 5
EPS_AUTOMATCH = 1e-6


# ---------- BLOQUE 5.11: máquina de estados del track ----------
class EstadoTrack(Enum):
    NUEVO = "nuevo"
    VISIBLE = "visible"
    OCLUIDO = "ocluido"
    PERDIDO = "perdido"
    RECUPERADO = "recuperado"


@dataclass
class TrackMemory:
    star_id: int
    rol: str
    estado: EstadoTrack = EstadoTrack.NUEVO
    frames_consecutivos_perdido: int = 0
    historial: list = field(default_factory=list)


# ---------- BLOQUES 2.1 y 2.5: Star y FieldModel ----------
@dataclass
class Star:
    id: int
    x: float
    y: float
    ra: float
    dec: float
    mag: float
    snr: float
    fwhm: float
    rol: str                      # "estudio", "referencia", "ninguno"
    vecinos: List[Dict] = field(default_factory=list)

    def __repr__(self):
        return f"Star(id={self.id}, rol={self.rol}, x={self.x:.1f}, y={self.y:.1f})"


@dataclass
class FieldModel:
    stars: Dict[int, Star]
    k_vecinos: int
    n_total: int
    n_estudio: int
    n_referencia: int
    n_auxiliares: int
    fwhm_medio: float
    fwhm_std: float
    reference_name: str
    reference_shape: tuple

    def get_catalog_positions(self):
        """(ids, xy) en el mismo orden - para KDTree/astroalign."""
        ids = list(self.stars.keys())
        xy = np.array([[self.stars[i].x, self.stars[i].y] for i in ids])
        return ids, xy


def crear_track_memories(field_model: FieldModel) -> Dict[int, TrackMemory]:
    return {sid: TrackMemory(star_id=sid, rol=field_model.stars[sid].rol)
            for sid in field_model.stars}


def _valor(row, columna: str) -> float:
    """Lee una columna opcional del catálogo; NaN si no existe o no es numérica."""
    try:
        return float(row[columna])
    except (KeyError, TypeError, ValueError):
        return float("nan")


# ---------- BLOQUE 2.2: descriptor geométrico (K vecinos) ----------
def build_geometric_descriptor(catalog, tree, idx, k, rol_por_id):
    """
    catalog: DataFrame con id, x_pixel, y_pixel (mag_calibrada y snr opcionales)
    tree: KDTree sobre catalog[["x_pixel","y_pixel"]]
    idx: posición (no id) de la estrella en el catálogo
    """
    row = catalog.iloc[idx]
    point = row[["x_pixel", "y_pixel"]].to_numpy(dtype=float)

    distances, indices = tree.query(point, k=k + 1)  # +1: incluye a sí misma
    distances, indices = distances[1:], indices[1:]

    mag_row = _valor(row, "mag_calibrada")
    snr_row = _valor(row, "snr")

    descriptor = []
    for dist, j in zip(distances, indices):
        other = catalog.iloc[j]
        dx = other["x_pixel"] - row["x_pixel"]
        dy = other["y_pixel"] - row["y_pixel"]
        descriptor.append({
            "neighbor_id": int(other["id"]),
            "distance": float(dist),
            "angle": float(np.degrees(np.arctan2(dy, dx))),
            "delta_mag": float(_valor(other, "mag_calibrada") - mag_row),
            "snr_ratio": float(_valor(other, "snr") / max(snr_row, 1e-6))
            if np.isfinite(snr_row) else float("nan"),
            "rol": rol_por_id[int(other["id"])],
        })
    return descriptor


# ---------- BLOQUE 3.2: detección con SEP en dos niveles ----------
def detect_sources_sep(image, fwhm_referencia, thresh_sigma=5.0, minarea_factor=0.5):
    data = np.ascontiguousarray(image.astype(np.float64))
    bkg = sep.Background(data)
    data_sub = data - bkg.back()

    minarea = max(3, int(np.pi * (fwhm_referencia * minarea_factor / 2) ** 2))
    objects = sep.extract(data_sub, thresh_sigma, err=bkg.globalrms, minarea=minarea)

    sources = pd.DataFrame({
        "x": objects["x"], "y": objects["y"],
        "flux": objects["flux"], "peak": objects["peak"],
        "a": objects["a"], "b": objects["b"],
    })
    return sources, bkg


def filter_by_shape(sources, fwhm_referencia, factor_min):
    tam_minimo = fwhm_referencia * factor_min
    return sources[
        (sources["a"] >= tam_minimo) & (sources["b"] >= tam_minimo)
    ].reset_index(drop=True)


# ---------- BLOQUE 6.1-A: estimador único de FWHM ----------
def fwhm_estimate(sources_df, fallback=None):
    """FWHM robusto: mediana sobre las N fuentes más brillantes."""
    if sources_df is None or len(sources_df) < MIN_FUENTES_FWHM:
        return fallback
    top = sources_df.sort_values("flux", ascending=False).head(N_TOP_FWHM)
    vals = FWHM_FACTOR * np.sqrt(
        top["a"].clip(lower=1e-3) * top["b"].clip(lower=1e-3)
    )
    return float(np.median(vals))


# ---------- BLOQUE 4.1: candidatos por ROI ----------
def get_candidates_for_frame(field_model, transform, sources, fwhm_frame, roi_factor=4.0):
    """Cada candidato lleva sus propios datos (nada de índices a otra tabla)."""
    ids_catalogo, xy_catalogo = field_model.get_catalog_positions()
    xy_predicha = transform(xy_catalogo)

    columnas = sources[["x", "y", "flux", "peak", "a", "b"]].to_numpy(dtype=float)
    frame_tree = KDTree(columnas[:, :2])
    roi = fwhm_frame * roi_factor

    candidatos_por_estrella = {}
    for star_id, (px, py) in zip(ids_catalogo, xy_predicha):
        candidatos = []
        for idx in frame_tree.query_ball_point([px, py], roi):
            x, y, flux, peak, a, b = columnas[idx]
            candidatos.append({
                "source_idx": int(idx),
                "distance": float(np.hypot(x - px, y - py)),
                "x": float(x), "y": float(y),
                "flux": float(flux), "peak": float(peak),
                "a": float(a), "b": float(b),
            })
        candidatos.sort(key=lambda c: c["distance"])
        candidatos_por_estrella[star_id] = {
            "prediccion": (float(px), float(py)), "candidatos": candidatos,
        }
    return candidatos_por_estrella, roi


# ---------- BLOQUES 4.2 - 4.5: los cuatro scores ----------
def position_score(distance, roi):
    return float(np.clip(1.0 - (distance / roi), 0.0, 1.0))


def photometry_score(flux_candidato, flux_referencia_catalogo, mag_tolerance=3.0):
    if flux_referencia_catalogo is None or not np.isfinite(flux_referencia_catalogo):
        return 0.5   # sin flujo de catálogo: score neutro (el notebook siempre lo tiene)
    if flux_candidato <= 0 or flux_referencia_catalogo <= 0:
        return 0.0
    delta_mag = -2.5 * np.log10(flux_candidato / flux_referencia_catalogo)
    return float(np.exp(-abs(delta_mag) / mag_tolerance))


def geometry_score(star, candidate_xy, xy_pred_by_id, frame_tree, sources_xy,
                   k, sigma_dist=15.0):
    """
    Compara dónde DEBERÍAN estar los vecinos del catálogo (ya transformados al
    frame) con los k vecinos reales más cercanos al candidato.
    xy_pred_by_id : {id: (x, y)} posición predicha de cada estrella del catálogo.
    frame_tree    : KDTree de las fuentes candidatas del frame (se construye 1 vez).
    """
    if not star.vecinos:
        return 1.0

    esperados = np.array([xy_pred_by_id[v["neighbor_id"]] for v in star.vecinos])

    k_consulta = min(k + 1, len(sources_xy))
    dist_obs, idx_obs = frame_tree.query(candidate_xy, k=k_consulta)
    dist_obs = np.atleast_1d(dist_obs)
    idx_obs = np.atleast_1d(idx_obs)

    # descartar el propio candidato (distancia ~0 a sí mismo)
    idx_sin_self = idx_obs[dist_obs > EPS_AUTOMATCH][:k]
    if idx_sin_self.size == 0:
        return 0.0

    observados = sources_xy[idx_sin_self]
    d_min = np.hypot(
        observados[None, :, 0] - esperados[:, None, 0],
        observados[None, :, 1] - esperados[:, None, 1],
    ).min(axis=1)
    return float(np.mean(np.exp(-(d_min ** 2) / (2 * sigma_dist ** 2))))


# ---------- BLOQUE 5.14: score de historial ----------
def historial_score(memory, candidato_flux, n_frames_referencia=5, sigma_flux_rel=0.3):
    detecciones_previas = [
        h for h in memory.historial[-n_frames_referencia:] if h["detectada"]
    ]
    if len(detecciones_previas) < 2:
        return 1.0  # sin historial suficiente todavía: neutral
    flujo_medio = np.mean([h["flux"] for h in detecciones_previas])
    diff_rel = abs(candidato_flux - flujo_medio) / max(flujo_medio, 1e-6)
    return float(np.exp(-diff_rel / sigma_flux_rel))


# ---------- BLOQUE 5.19: score híbrido ----------
def compute_hybrid_score(star_id, candidato, field_model, xy_pred_by_id, frame_tree,
                         sources_xy, flujo_catalogo, roi, k_vecinos, pesos,
                         track_memory=None, sigma_dist=15.0, mag_tolerance=3.0,
                         hist_n=5, hist_sigma=0.3):
    score_pos = position_score(candidato["distance"], roi)
    score_photo = photometry_score(
        candidato["flux"], flujo_catalogo.get(star_id), mag_tolerance
    )
    score_geom = geometry_score(
        field_model.stars[star_id], [candidato["x"], candidato["y"]],
        xy_pred_by_id, frame_tree, sources_xy, k_vecinos, sigma_dist,
    )
    score_hist = (
        historial_score(track_memory, candidato["flux"], hist_n, hist_sigma)
        if track_memory is not None else 1.0
    )
    total = (
        pesos["posicion"] * score_pos
        + pesos["geometria"] * score_geom
        + pesos["fotometria"] * score_photo
        + pesos["historial"] * score_hist
    )
    return {
        "score_posicion": score_pos,
        "score_geometria": score_geom,
        "score_fotometria": score_photo,
        "score_historial": score_hist,
        "score_hibrido": total,
    }


# ---------- BLOQUE 6.1-B: pesos y umbral adaptativos ----------
def pesos_adaptativos(pesos_base, fwhm_frame=None, fwhm_referencia=None):
    if fwhm_frame is None or fwhm_referencia is None:
        return dict(pesos_base)
    ratio = fwhm_frame / fwhm_referencia
    if ratio <= 1.15:
        return dict(pesos_base)
    desplazamiento = min(0.08, (ratio - 1.15) * 0.20)
    ajustados = dict(pesos_base)
    ajustados["posicion"] = max(0.20, pesos_base["posicion"] - desplazamiento)
    ajustados["geometria"] = min(0.45, pesos_base["geometria"] + desplazamiento)
    total = sum(ajustados.values())
    return {k: v / total for k, v in ajustados.items()}


def umbral_adaptativo(umbral_base, registro_degradado, factor_penalizacion=0.03):
    return umbral_base + factor_penalizacion if registro_degradado else umbral_base


# ---------- BLOQUE 5.13: actualización de estado ----------
def update_track_state(memory, detectada, max_lost):
    estado_anterior = memory.estado
    if detectada:
        nuevo_estado = (
            EstadoTrack.RECUPERADO
            if estado_anterior in (EstadoTrack.OCLUIDO, EstadoTrack.PERDIDO)
            else EstadoTrack.VISIBLE
        )
        memory.frames_consecutivos_perdido = 0
    else:
        memory.frames_consecutivos_perdido += 1
        nuevo_estado = (
            EstadoTrack.PERDIDO
            if memory.frames_consecutivos_perdido > max_lost
            else EstadoTrack.OCLUIDO
        )
    memory.estado = nuevo_estado
    return nuevo_estado


# ---------- BLOQUE 5.16: explicabilidad (XAI) ----------
UMBRAL_EVIDENCIA = 0.7


def generar_explicacion(star_id, rol, scores, pesos, umbral=UMBRAL_EVIDENCIA):
    lineas = [f"Track {star_id} ({rol}) — score total: {scores['score_hibrido']:.3f}"]
    etiquetas = {
        "score_posicion": ("Posición", "posicion"),
        "score_geometria": ("Geometría", "geometria"),
        "score_fotometria": ("Fotometría", "fotometria"),
        "score_historial": ("Historial", "historial"),
    }
    for clave, (etiqueta, peso_key) in etiquetas.items():
        valor = scores[clave]
        marca = "✓" if valor >= umbral else "✗"
        lineas.append(f"  {marca} {etiqueta:10}: {valor:.3f}  (peso {pesos[peso_key]:.2f})")
    return "\n".join(lineas)


def registro_guiado(transform_previo, ref_xy, frame_xy, fwhm_frame, radio_busqueda,
                    min_matches=8, n_max=200):
    """
    Respaldo cuando astroalign falla (MaxIterError). Parte de la última
    transformación válida y busca la corrección residual por votación de
    desplazamientos (sin depender del ranking por brillo), y luego ajusta una
    similitud (traslación + rotación + escala) con los pares encontrados.
    Devuelve (transform, n_matches, rms) o None si no es fiable.
    """
    from skimage.transform import SimilarityTransform
    if transform_previo is None or len(ref_xy) < 3 or len(frame_xy) < 3:
        return None
    ref = np.asarray(ref_xy, dtype=float)[:n_max]
    frm = np.asarray(frame_xy, dtype=float)[:n_max]
    pred = transform_previo(ref)

    # Votación: histograma 2D de todos los desplazamientos (detección - predicción)
    off = (frm[None, :, :] - pred[:, None, :]).reshape(-1, 2)
    off = off[np.hypot(off[:, 0], off[:, 1]) <= radio_busqueda]
    if len(off) < min_matches:
        return None
    celda = max(2.0, fwhm_frame)
    ix = np.floor(off[:, 0] / celda).astype(int)
    iy = np.floor(off[:, 1] / celda).astype(int)
    claves, cuentas = np.unique(np.column_stack([ix, iy]), axis=0, return_counts=True)
    mejor = claves[np.argmax(cuentas)]
    cerca = (np.abs(ix - mejor[0]) <= 1) & (np.abs(iy - mejor[1]) <= 1)
    delta = np.median(off[cerca], axis=0)

    # Ajuste de similitud por mínimos cuadrados (Umeyama), 3 iteraciones
    tol = max(2.0, 1.5 * fwhm_frame)
    frm_tree = KDTree(frm)
    T = transform_previo.params.copy()
    T[:2, 2] += delta
    for _ in range(3):
        pr = (T[:2, :2] @ ref.T).T + T[:2, 2]
        d, j = frm_tree.query(pr, distance_upper_bound=tol)
        ok = np.isfinite(d)
        # cada detección se usa una sola vez (la más cercana)
        _, primeras = np.unique(j[ok], return_index=True)
        idx_ref = np.flatnonzero(ok)[primeras]
        if len(idx_ref) < min_matches:
            return None
        a, b = ref[idx_ref], frm[j[idx_ref]]
        ma, mb = a.mean(0), b.mean(0)
        A, B = a - ma, b - mb
        U, S, Vt = np.linalg.svd(B.T @ A)
        D = np.diag([1.0, np.sign(np.linalg.det(U @ Vt))])
        R = U @ D @ Vt
        esc = (S * np.diag(D)).sum() / (A ** 2).sum()
        t = mb - esc * R @ ma
        T = np.eye(3)
        T[:2, :2] = esc * R
        T[:2, 2] = t
    pr = (T[:2, :2] @ a.T).T + T[:2, 2]
    rms = float(np.sqrt(np.mean(np.sum((pr - b) ** 2, axis=1))))
    if rms > max(2.0, 0.35 * fwhm_frame) or not (0.97 < esc < 1.03):
        return None
    return SimilarityTransform(matrix=T), int(len(idx_ref)), rms


def _xy_por_brillo(sources: pd.DataFrame) -> np.ndarray:
    """astroalign asume que los puntos vienen ordenados por brillo y solo usa los
    ~50 primeros; SEP los devuelve ordenados por posición, no por flujo."""
    return sources.sort_values("flux", ascending=False)[["x", "y"]].to_numpy(dtype=float)


class TrackingService:
    FITS_EXTENSIONS = (".fits", ".fit", ".fts")
    CONFIG = {
        # --- Detección SEP (BLOQUE 3.2) ---
        "sep_thresh_sigma": 5.0,
        "sep_minarea_factor": 0.5,
        "factor_min_registro": 0.3,      # conjunto estricto -> astroalign
        "factor_min_candidatos": 0.12,   # conjunto permisivo -> candidatos
        # --- Asociación (BLOQUES 4.x, 5.x, 6.1) ---
        "k_vecinos_max": 4,
        "roi_factor": 4.0,
        "roi_factor_degradado": 7.0,
        "costo_sin_candidato": 10.0,
        "umbral_score_minimo": 0.5,
        "factor_penalizacion_umbral": 0.03,
        "sigma_dist_geometria": 15.0,
        "mag_tolerance": 3.0,
        "historial_n_frames": 5,
        "historial_sigma_flux_rel": 0.3,
        "pesos": {"posicion": 0.35, "geometria": 0.30,
                  "fotometria": 0.20, "historial": 0.15},
        # --- Máquina de estados (BLOQUE 5.12) ---
        # --- Registro: respaldo cuando astroalign falla ---
        "guiado_radio_px": 150.0,
        "guiado_min_matches": 8,
        "max_frames_perdido_default": 5,
        "max_frames_perdido_margen": 2,
        # Si es True, en frames donde la estrella no fue asociada se mide la
        # apertura en la posición predicha (comportamiento del servicio anterior
        # para frames borrosos). El notebook NO lo hace: por defecto False.
        "medir_no_asociadas_en_prediccion": False,
        # --- FWHM ---
        "default_fwhm": 9.0,
        "min_fwhm": 4.0,
        "max_fwhm": 18.0,
        # --- Fotometría de apertura ---
        "min_snr_photometry": 4.0,
        # En frames borrosos el S/R cae por el seeing, no por la estrella:
        # se acepta un umbral menor y se propaga el error real.
        "min_snr_factor_borrosa": 0.5,
        "aperture_factor": 1.5,
        "annulus_in_factor": 2.2,
        "annulus_out_factor": 3.5,
        "sky_sigma_clip": 3.0,
        "sky_min_pixels": 20,
        "centroid_half_window_factor": 1.5,
        "max_centroid_correction": 12.0,
        # --- Fotometría diferencial ---
        "ensemble_min_refs": 2,
        "ensemble_sigma_clip": 2.5,
    }

    def __init__(self, project_dir: str, catalog_path: str,
                 reference_path: str, reference_ids: list,
                 study_id: int):
        self.project_dir = os.path.abspath(project_dir)
        self.catalog_path = catalog_path
        self.reference_path = os.path.abspath(reference_path)
        self.reference_ids = [int(i) for i in reference_ids]
        self.study_id = int(study_id)
        self.catalog = pd.read_csv(catalog_path)
        self.field_catalog = self._get_field_catalog()
        self.field_points = self.field_catalog[
            ["x_pixel", "y_pixel"]
        ].to_numpy(dtype=np.float64)
        self.field_index_by_id = dict(zip(
            self.field_catalog["id"].astype(int),
            range(len(self.field_catalog)),
        ))
        self.stars = self._get_selected_stars()
        self.reference_stars = self.stars[
            self.stars["id"].isin(self.reference_ids)
        ].copy()
        self.study_star = self.stars[
            self.stars["id"] == self.study_id
        ].iloc[0]
        self.measurement_rows: list[dict] = []

        # Estado del seguimiento (se llena en run())
        self.field_model: FieldModel | None = None
        self.track_memories: Dict[int, TrackMemory] = {}
        self.fwhm_ref_seeing: float | None = None
        self.flujo_catalogo: Dict[int, float] = {}
        self.max_frames_perdido: int = self.CONFIG["max_frames_perdido_default"]
        self.log_frames: list[dict] = []
        self.debug_frames: dict = {}
        self._ref_reg_xy: np.ndarray | None = None
        self._ref_reg_xy_sep: np.ndarray | None = None

    # ------------------------------------------------------------------
    # Imagen de referencia y modelo de campo (BLOQUES 1.13, 2.x, 6.1-A)
    # ------------------------------------------------------------------
    def _preparar_referencia(self) -> None:
        cfg = self.CONFIG
        reference_image, _ = self._read_fits(self.reference_path)
        catalogo = self.field_catalog

        # FWHM medio del catálogo (solo se usa para minarea y filtros de forma)
        fwhm_cat = (
            pd.to_numeric(catalogo["fwhm_estimado"], errors="coerce")
            if "fwhm_estimado" in catalogo.columns else pd.Series(dtype=float)
        ).dropna()
        fwhm_cat = fwhm_cat[fwhm_cat > 0]

        if len(fwhm_cat):
            fwhm_medio = float(fwhm_cat.mean())
            fwhm_std = float(fwhm_cat.std()) if len(fwhm_cat) > 1 else 0.0
        else:
            # Sin fwhm_estimado en el catálogo: se estima desde la propia referencia.
            # Se usa el filtro permisivo: con una semilla errónea el estricto
            # podría descartar todas las estrellas antes de poder medir nada.
            semilla = cfg["default_fwhm"]
            raw, _ = detect_sources_sep(
                reference_image, semilla,
                cfg["sep_thresh_sigma"], cfg["sep_minarea_factor"])
            laxo = filter_by_shape(raw, semilla, cfg["factor_min_candidatos"])
            fwhm_medio = fwhm_estimate(laxo, fallback=semilla)
            fwhm_std = 0.0

        raw, _ = detect_sources_sep(
            reference_image, fwhm_medio,
            cfg["sep_thresh_sigma"], cfg["sep_minarea_factor"])
        reg = filter_by_shape(raw, fwhm_medio, cfg["factor_min_registro"])
        cand = filter_by_shape(raw, fwhm_medio, cfg["factor_min_candidatos"])
        if len(reg) < 3:
            raise ValueError(
                "La imagen de referencia tiene menos de 3 fuentes detectables; "
                "no se puede registrar la secuencia"
            )

        self.fwhm_ref_seeing = fwhm_estimate(reg, fallback=fwhm_medio)
        self._ref_reg_xy = _xy_por_brillo(reg)
        self._ref_reg_xy_sep = reg[["x", "y"]].to_numpy(dtype=float)

        # Flujo de catálogo (para el score fotométrico)
        self.flujo_catalogo = self._flujos_de_catalogo(cand)

        # Roles y descriptores geométricos
        rol_por_id = {
            int(i): ("estudio" if int(i) == self.study_id
                     else "referencia" if int(i) in self.reference_ids
                     else "ninguno")
            for i in catalogo["id"]
        }
        n_total = len(catalogo)
        k_vecinos = min(cfg["k_vecinos_max"], max(n_total - 1, 1))
        tree = KDTree(self.field_points)

        stars: Dict[int, Star] = {}
        for idx in range(n_total):
            row = catalogo.iloc[idx]
            star_id = int(row["id"])
            stars[star_id] = Star(
                id=star_id,
                x=float(row["x_pixel"]), y=float(row["y_pixel"]),
                ra=_valor(row, "RA"), dec=_valor(row, "DEC"),
                mag=_valor(row, "mag_calibrada"),
                snr=_valor(row, "snr"),
                fwhm=_valor(row, "fwhm_estimado"),
                rol=rol_por_id[star_id],
                vecinos=build_geometric_descriptor(
                    catalogo, tree, idx, k_vecinos, rol_por_id),
            )

        n_estudio = sum(r == "estudio" for r in rol_por_id.values())
        n_referencia = sum(r == "referencia" for r in rol_por_id.values())
        self.field_model = FieldModel(
            stars=stars,
            k_vecinos=k_vecinos,
            n_total=n_total,
            n_estudio=n_estudio,
            n_referencia=n_referencia,
            n_auxiliares=n_total - n_estudio - n_referencia,
            fwhm_medio=fwhm_medio,
            fwhm_std=fwhm_std,
            reference_name=os.path.basename(self.reference_path),
            reference_shape=reference_image.shape,
        )

    def _flujos_de_catalogo(self, sources_ref_cand: pd.DataFrame) -> Dict[int, float]:
        """flujo_neto del catálogo; si falta, se mide en la referencia con SEP."""
        flujos: Dict[int, float] = {}
        tree = (KDTree(sources_ref_cand[["x", "y"]].to_numpy(dtype=float))
                if len(sources_ref_cand) else None)
        radio = max(3.0, float(self.fwhm_ref_seeing))
        for _, row in self.field_catalog.iterrows():
            star_id = int(row["id"])
            flujo = _valor(row, "flujo_neto")
            if (not np.isfinite(flujo) or flujo <= 0) and tree is not None:
                dist, j = tree.query([row["x_pixel"], row["y_pixel"]])
                flujo = (float(sources_ref_cand.iloc[int(j)]["flux"])
                         if dist <= radio else float("nan"))
            flujos[star_id] = flujo
        return flujos

    def _derivar_max_frames_perdido(self, categorias: list[str]) -> int:
        """BLOQUE 5.12: percentil 90 de las rachas de frames no-buenos + margen."""
        rachas, contador = [], 0
        for categoria in categorias:
            if categoria not in ("buenas", "sin_clasificar"):
                contador += 1
            elif contador > 0:
                rachas.append(contador)
                contador = 0
        if contador > 0:
            rachas.append(contador)
        if not rachas:
            return self.CONFIG["max_frames_perdido_default"]
        return int(np.ceil(np.percentile(rachas, 90))) + \
            self.CONFIG["max_frames_perdido_margen"]

    def _get_field_catalog(self) -> pd.DataFrame:
        required = {"id", "x_pixel", "y_pixel"}
        missing = required.difference(self.catalog.columns)
        if missing:
            raise ValueError(
                f"Faltan columnas del catálogo: {', '.join(sorted(missing))}"
            )
        field = self.catalog.copy()
        for column in required:
            field[column] = pd.to_numeric(field[column], errors="coerce")
        field = field.dropna(subset=["id", "x_pixel", "y_pixel"]).copy()
        if not np.all(np.isclose(field["id"], np.round(field["id"]))):
            raise ValueError("Los IDs del catálogo deben ser enteros")
        field["id"] = field["id"].astype(int)
        if field["id"].duplicated().any():
            raise ValueError("El catálogo contiene IDs de estrella duplicados")
        if len(field) < 3:
            raise ValueError("Se necesitan al menos 3 estrellas para registrar el campo")
        return field.reset_index(drop=True)

    @classmethod
    def list_frames(cls, project_dir: str, reference_path: str) -> list[str]:
        project_dir = os.path.abspath(project_dir)
        candidates = []
        result_dir = os.path.join(project_dir, "resultados_fits")
        reports = glob.glob(os.path.join(result_dir, "resultados_fits_*.csv"))

        if reports:
            try:
                report_path = max(reports, key=os.path.getmtime)
                report = pd.read_csv(report_path)
                if {"archivo", "categoria"}.issubset(report.columns):
                    eligible = report[
                        report["categoria"].astype(str).str.strip().str.casefold()
                        .isin({"buenas", "borrosas", "malas", "sin_estrellas"})
                    ]
                    for value in eligible["archivo"].dropna():
                        path = str(value).strip()
                        if not os.path.isabs(path):
                            path = os.path.join(project_dir, path)
                        if os.path.isfile(path):
                            candidates.append(os.path.abspath(path))
            except (OSError, pd.errors.ParserError, UnicodeDecodeError):
                pass

        if not candidates:
            search_dirs = [project_dir,
                           os.path.join(project_dir, "astrometry_output", "fits_descargados")]
            for folder in search_dirs:
                if os.path.isdir(folder):
                    candidates.extend(
                        os.path.abspath(path)
                        for extension in cls.FITS_EXTENSIONS
                        for path in glob.glob(os.path.join(folder, f"*{extension}"))
                    )

        if os.path.isfile(reference_path):
            candidates.append(os.path.abspath(reference_path))

        unique = {os.path.normcase(path): path for path in candidates}
        return sorted(unique.values(), key=lambda path: (path != os.path.abspath(reference_path), path.casefold()))

    @classmethod
    def frame_categories(
        cls, project_dir: str, frame_paths: list[str]
    ) -> dict[str, str]:
        project_dir = os.path.abspath(project_dir)
        result_dir = os.path.join(project_dir, "resultados_fits")
        reports = glob.glob(os.path.join(result_dir, "resultados_fits_*.csv"))
        if not reports:
            return {}

        try:
            report_path = max(reports, key=os.path.getmtime)
            report = pd.read_csv(report_path)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError):
            return {}
        if not {"archivo", "categoria"}.issubset(report.columns):
            return {}

        categories_by_path = {}
        categories_by_name = {}
        for _, record in report.iterrows():
            if pd.isna(record["archivo"]) or pd.isna(record["categoria"]):
                continue
            filename = str(record["archivo"]).strip()
            category = str(record["categoria"]).strip().casefold()
            if not filename or not category:
                continue
            reported_path = filename
            if not os.path.isabs(reported_path):
                reported_path = os.path.join(project_dir, reported_path)
            categories_by_path[os.path.normcase(os.path.abspath(reported_path))] = category
            categories_by_name.setdefault(os.path.basename(filename).casefold(), set()).add(category)

        frame_category_by_path = {}
        for frame_path in frame_paths:
            absolute_path = os.path.normcase(os.path.abspath(frame_path))
            category = categories_by_path.get(absolute_path)
            if category is None:
                possible_categories = categories_by_name.get(
                    os.path.basename(frame_path).casefold(), set()
                )
                if len(possible_categories) == 1:
                    category = next(iter(possible_categories))
            if category is not None:
                frame_category_by_path[absolute_path] = category
        return frame_category_by_path

    def _get_selected_stars(self) -> pd.DataFrame:
        required = {"id", "x_pixel", "y_pixel"}
        missing = required.difference(self.catalog.columns)
        if missing:
            raise ValueError(f"Faltan columnas del catálogo: {', '.join(sorted(missing))}")

        catalog = self.field_catalog.copy()
        catalog_ids = set(catalog["id"])
        if self.study_id not in catalog_ids:
            raise ValueError("La estrella de estudio no está en el catálogo")
        if not self.reference_ids:
            raise ValueError("Selecciona al menos una estrella de referencia")
        if not set(self.reference_ids).issubset(catalog_ids):
            raise ValueError("Una o más estrellas de referencia no están en el catálogo")
        if self.study_id in self.reference_ids:
            raise ValueError("La estrella de estudio no puede ser una referencia")
        selected_ids = set(self.reference_ids) | {self.study_id}
        return catalog[catalog["id"].isin(selected_ids)].reset_index(drop=True)

    @staticmethod
    def _read_fits(path: str) -> tuple[np.ndarray, fits.Header]:
        with fits.open(path, memmap=False) as hdul:
            data = hdul[0].data
            if data is None:
                for hdu in hdul[1:]:
                    if hdu.data is not None:
                        data = hdu.data
                        break
            if data is None:
                raise ValueError("El FITS no contiene datos de imagen")
            if data.ndim == 2:
                image = data
            elif data.ndim == 3 and data.shape[0] == 3:
                image = 0.299 * data[0] + 0.587 * data[1] + 0.114 * data[2]
            elif data.ndim == 3:
                image = data[0]
            elif data.ndim == 4:
                image = data[0, 0]
            else:
                raise ValueError(f"Dimensiones FITS no soportadas: {data.shape}")
            return np.ascontiguousarray(np.nan_to_num(image, nan=0.0), dtype=np.float64), hdul[0].header.copy()

    @staticmethod
    def _timestamp(header: fits.Header) -> float | None:
        try:
            if header.get("MJD-OBS") is not None:
                return float(header["MJD-OBS"])
            if header.get("JD") is not None:
                return float(
                    Time(float(header["JD"]), format="jd", scale="utc").mjd
                )
            if header.get("DATE-OBS"):
                return float(Time(header["DATE-OBS"], format="isot", scale="utc").mjd)
        except (TypeError, ValueError, OverflowError):
            try:
                return float(Time(header["DATE-OBS"], scale="utc").mjd)
            except Exception:
                return None
        return None

    @classmethod
    def _measure_position(
        cls,
        image: np.ndarray,
        x: float,
        y: float,
        fwhm: float,
        sky_std: float,
        blurred: bool = False,
    ) -> dict | None:
        cfg = cls.CONFIG
        fwhm = float(np.clip(fwhm, cfg["min_fwhm"], cfg["max_fwhm"]))
        aperture_radius = max(fwhm * cfg["aperture_factor"], 3.0)
        annulus_inner = max(fwhm * cfg["annulus_in_factor"], 6.0)
        annulus_outer = max(fwhm * cfg["annulus_out_factor"], 9.0)
        aperture = CircularAperture([(x, y)], r=aperture_radius)
        annulus = CircularAnnulus(
            [(x, y)], r_in=annulus_inner, r_out=annulus_outer
        )
        photometry = aperture_photometry(image, [aperture, annulus])

        mask = annulus.to_mask(method="center")[0]
        annulus_data = mask.multiply(image)
        annulus_pixels = (
            annulus_data[mask.data > 0]
            if annulus_data is not None else np.array([], dtype=float)
        )
        annulus_pixels = annulus_pixels[np.isfinite(annulus_pixels)]
        n_ap = float(aperture.area)
        if len(annulus_pixels) >= cfg["sky_min_pixels"]:
            _, sky_median, sky_rms = sigma_clipped_stats(
                annulus_pixels, sigma=cfg["sky_sigma_clip"]
            )
            sky_rms = float(sky_rms)
            n_ann = float(len(annulus_pixels))
        else:
            sky_median = (
                float(photometry["aperture_sum_1"][0])
                / max(float(annulus.area), 1.0)
            )
            sky_rms = float(sky_std)
            n_ann = float(annulus.area)

        background_flux = float(sky_median) * n_ap
        net_flux = float(photometry["aperture_sum_0"][0]) - background_flux
        if not np.isfinite(net_flux) or net_flux <= 0:
            return None

        # Varianza de la apertura: ruido de Poisson de la fuente más el
        # ruido del cielo local (RMS del anillo) y su incertidumbre al
        # estimar el nivel de cielo con n_ann píxeles. Usar el RMS del
        # anillo evita depender del ruido global del frame.
        sky_rms = max(float(sky_rms), 1e-6)
        noise_variance = max(
            net_flux
            + n_ap * sky_rms ** 2 * (1.0 + n_ap / max(n_ann, 1.0)),
            1e-6,
        )
        snr = net_flux / np.sqrt(noise_variance)
        if not np.isfinite(snr) or (
            blurred
            and snr < cfg["min_snr_photometry"] * cfg["min_snr_factor_borrosa"]
        ):
            return None
        return {
            "flux": net_flux,
            "mag_instrumental": float(-2.5 * np.log10(net_flux)),
            "snr": float(snr),
            "mag_error": float(1.0857 / max(snr, 0.1)),
            "aperture_radius": float(aperture_radius),
        }

    @classmethod
    def _refine_centroid(
        cls, image: np.ndarray, x: float, y: float, fwhm: float
    ) -> tuple[float, float]:
        height, width = image.shape
        half_window = int(max(
            5, round(cls.CONFIG["centroid_half_window_factor"] * fwhm)
        ))
        center_x, center_y = int(round(x)), int(round(y))
        x1, x2 = max(0, center_x - half_window), min(
            width, center_x + half_window + 1
        )
        y1, y2 = max(0, center_y - half_window), min(
            height, center_y + half_window + 1
        )
        patch = image[y1:y2, x1:x2].astype(float)
        if patch.size == 0:
            return float(x), float(y)
        _, median, std = sigma_clipped_stats(patch, sigma=3.0)
        weights = patch - median
        weights[weights < 3.0 * std] = 0.0
        total = float(weights.sum())
        if not np.isfinite(total) or total <= 0:
            return float(x), float(y)
        yy, xx = np.indices(patch.shape)
        refined_x = float((weights * (xx + x1)).sum() / total)
        refined_y = float((weights * (yy + y1)).sum() / total)
        if np.hypot(refined_x - x, refined_y - y) > cls.CONFIG[
            "max_centroid_correction"
        ]:
            return float(x), float(y)
        return refined_x, refined_y

    @classmethod
    def _apply_differential_photometry(
        cls,
        measurements: list[dict],
        target_rows: list[dict],
        reference_ids: list[int],
        study_id: int,
    ) -> None:
        min_snr = cls.CONFIG["min_snr_photometry"]
        blurred_factor = cls.CONFIG["min_snr_factor_borrosa"]

        def _is_good(row: dict) -> bool:
            return (
                str(row.get("category", "")).strip().casefold()
                == "buenas"
            )

        def _snr_threshold(row: dict) -> float:
            return min_snr * (1.0 if _is_good(row) else blurred_factor)

        def _valid(row: dict) -> bool:
            return (
                row.get("flux") is not None
                and row["flux"] > 0
                and row.get("snr") is not None
                and row["snr"] >= _snr_threshold(row)
            )

        # Mediana de cada referencia anclada a frames buenas y detectadas;
        # si una referencia no aparece en ninguna buena se rellena con
        # todas las categorías (se registra el origen en el CSV).
        reference_medians: dict[int, float] = {}
        reference_median_sources: dict[int, str] = {}
        for reference_id in reference_ids:
            for source_name, only_good in (("buenas", True), ("todas", False)):
                valid_fluxes = [
                    row["flux"] for row in measurements
                    if row["star_id"] == reference_id
                    and _valid(row)
                    and (not only_good or _is_good(row))
                ]
                if valid_fluxes:
                    reference_medians[reference_id] = float(
                        np.median(valid_fluxes)
                    )
                    reference_median_sources[reference_id] = source_name
                    break

        by_frame: dict[str, list[dict]] = {}
        for row in measurements:
            by_frame.setdefault(row["frame"], []).append(row)
        transmissions = {}
        for frame, frame_rows in by_frame.items():
            ratios = []
            used_references = []
            sources_used = set()
            for reference_id in reference_ids:
                reference = next(
                    (row for row in frame_rows
                     if row["star_id"] == reference_id),
                    None,
                )
                if (
                    reference is None
                    or reference_id not in reference_medians
                    or not _valid(reference)
                ):
                    continue
                ratios.append(
                    reference["flux"] / reference_medians[reference_id]
                )
                used_references.append(reference_id)
                sources_used.add(
                    reference_median_sources.get(reference_id, "todas")
                )
            transmission = None
            sigma_transmission = None
            if len(ratios) >= cls.CONFIG["ensemble_min_refs"]:
                median_ratio = float(np.median(ratios))
                ratio_std = (
                    float(np.std(ratios, ddof=1))
                    if len(ratios) > 1 else 0.0
                )
                if ratio_std > 0:
                    clean = [
                        ratio for ratio in ratios
                        if abs(ratio - median_ratio)
                        <= cls.CONFIG["ensemble_sigma_clip"] * ratio_std
                    ]
                else:
                    clean = list(ratios)
                if len(clean) >= cls.CONFIG["ensemble_min_refs"]:
                    transmission = float(np.median(clean))
                    # Error de la mediana del ensemble (ddof=1): la
                    # dispersión entre referencias es la incertidumbre
                    # real de la transmisión, no un valor fijo.
                    sigma_transmission = (
                        float(np.std(clean, ddof=1) / np.sqrt(len(clean)))
                        if len(clean) > 1 else 0.0
                    )
            transmissions[frame] = (
                transmission, used_references, sigma_transmission,
                ";".join(sorted(sources_used)),
            )

        def _target_fluxes(only_good: bool) -> list[float]:
            return [
                row["flux"] for row in measurements
                if row["star_id"] == study_id
                and _valid(row)
                and (not only_good or _is_good(row))
            ]

        target_fluxes = _target_fluxes(True) or _target_fluxes(False)
        median_target_flux = (
            float(np.median(target_fluxes)) if target_fluxes else None
        )
        target_measurements = {
            row["frame"]: row for row in measurements
            if row["star_id"] == study_id
        }
        for row in target_rows:
            (transmission, used_references, sigma_transmission,
             reference_source) = transmissions.get(
                row["frame"], (None, [], None, "")
            )
            row["transmission"] = transmission
            row["sigma_transmission"] = sigma_transmission
            row["reference_ids_used"] = ";".join(
                str(star_id) for star_id in used_references
            )
            row["n_refs"] = len(used_references)
            row["reference_median_source"] = reference_source
            row["median_target_flux"] = median_target_flux
            row["snr_threshold"] = _snr_threshold(row)
            row["normalized_flux"] = None
            row["mag_differential"] = None
            row["mag"] = None
            row["mag_error"] = None
            row["mag_error_instrumental"] = None
            row["error_complete"] = False
            row["curve_eligible"] = False
            measured = target_measurements.get(row["frame"])
            if measured is not None and measured["snr"] is not None:
                row["snr"] = measured["snr"]
                row["flux"] = measured["flux"]
                row["mag_instrumental"] = measured["mag_instrumental"]
                row["mag_error_instrumental"] = measured["mag_error"]
                row["mag_error"] = measured["mag_error"]
                row["aperture_radius"] = measured["aperture_radius"]
            if (
                transmission is not None
                and transmission > 0
                and median_target_flux is not None
                and median_target_flux > 0
                and measured is not None
                and measured["flux"] is not None
                and measured["flux"] > 0
                and measured["snr"] is not None
                and measured["snr"] >= row["snr_threshold"]
            ):
                normalized_flux = (
                    measured["flux"] / transmission / median_target_flux
                )
                row["normalized_flux"] = float(normalized_flux)
                row["mag_differential"] = float(
                    -2.5 * np.log10(normalized_flux)
                )
                row["mag"] = row["mag_differential"]
                row["curve_eligible"] = True
                instrumental_error = float(
                    row["mag_error_instrumental"] or 0.0
                )
                if sigma_transmission is not None:
                    transmission_error = (
                        1.0857 * sigma_transmission / transmission
                    )
                    row["mag_error"] = float(np.hypot(
                        instrumental_error, transmission_error
                    ))
                    row["error_complete"] = True
                else:
                    row["mag_error"] = instrumental_error
            row["zp"] = None
            row["zp_error"] = None

    def _load_report_times(self) -> dict[str, float]:
        result_dir = os.path.join(self.project_dir, "resultados_fits")
        reports = glob.glob(os.path.join(result_dir, "resultados_fits_*.csv"))
        if not reports:
            return {}
        report_path = max(reports, key=os.path.getmtime)
        try:
            report = pd.read_csv(report_path)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise ValueError(
                f"No se pudo leer el informe de clasificación {report_path}: {exc}"
            ) from exc
        if not {"archivo", "fecha_obs"}.issubset(report.columns):
            return {}

        timestamps = {}
        for _, record in report.iterrows():
            if pd.isna(record["archivo"]) or pd.isna(record["fecha_obs"]):
                continue
            try:
                mjd = float(Time(str(record["fecha_obs"]), scale="utc").mjd)
            except (TypeError, ValueError, OverflowError):
                continue
            timestamps[os.path.basename(str(record["archivo"])).casefold()] = mjd
        return timestamps


    # ------------------------------------------------------------------
    # Procesamiento de un frame (BLOQUE 6.1-C: procesar_frame)
    # ------------------------------------------------------------------
    def _medir_seguro(self, image, x, y, fwhm, sky_std, blurred, frame_id, star_id):
        try:
            return self._measure_position(image, x, y, fwhm, sky_std, blurred=blurred)
        except Exception:
            logger.exception(
                "Falló la fotometría de la estrella %s en el frame %s",
                star_id,
                frame_id,
            )
            return None

    def _procesar_frame(
        self,
        frame_path: str,
        image: np.ndarray,
        categoria: str,
        mjd: float | None,
        time_hours: float,
        track_memories: Dict[int, TrackMemory],
        transform_previo,
    ) -> dict:
        cfg = self.CONFIG
        fm = self.field_model
        frame_id = os.path.basename(frame_path)
        is_blurred = categoria != "buenas"
        ids_clave = {self.study_id, *self.reference_ids}
        max_lost = self.max_frames_perdido

        # --- Detección en dos niveles (BLOQUE 3.2) ---
        # La detección usa el FWHM medio del catálogo solo para minarea/filtros;
        # el seeing real del frame se mide después (BLOQUE 6.1-A).
        sources_raw, bkg = detect_sources_sep(
            image, fm.fwhm_medio, cfg["sep_thresh_sigma"], cfg["sep_minarea_factor"])
        sources_reg = filter_by_shape(sources_raw, fm.fwhm_medio, cfg["factor_min_registro"])
        sources_cand = filter_by_shape(sources_raw, fm.fwhm_medio, cfg["factor_min_candidatos"])
        fwhm_frame = fwhm_estimate(sources_reg, fallback=self.fwhm_ref_seeing)
        sky_std = max(float(bkg.globalrms), 1e-6)

        # --- Registro con astroalign (BLOQUE 3.4) ---
        # Cadena de intentos (cada uno solo si falla el anterior):
        #  1) astroalign con los puntos ordenados por brillo
        #  2) astroalign con el orden original de SEP (lo que hacía el notebook)
        #  3) registro guiado desde la última transformación válida
        #  4) reutilizar la última transformación válida con ROI ampliado (notebook)
        transform, registro_ok, registro_degradado = None, False, False
        n_puntos, error_registro, metodo_registro = 0, None, None
        frame_xy_brillo = _xy_por_brillo(sources_reg)
        frame_xy_sep = sources_reg[["x", "y"]].to_numpy(dtype=float)
        ref_xy_sep = self._ref_reg_xy_sep
        for nombre, ref_pts, frm_pts in (
            ("astroalign", self._ref_reg_xy, frame_xy_brillo),
            ("astroalign_orden_sep", ref_xy_sep, frame_xy_sep),
        ):
            try:
                transform, (matched_source, _) = astroalign.find_transform(ref_pts, frm_pts)
                registro_ok, n_puntos, metodo_registro = True, len(matched_source), nombre
                break
            except Exception as exc:
                if error_registro is None:
                    error_registro = f"{type(exc).__name__}: {exc}"
        if not registro_ok and transform_previo is not None:
            guiado = registro_guiado(
                transform_previo, self._ref_reg_xy, frame_xy_brillo, fwhm_frame,
                cfg["guiado_radio_px"], cfg["guiado_min_matches"])
            if guiado is not None:
                transform, n_puntos, _ = guiado
                registro_ok, metodo_registro = True, "guiado"
            else:
                transform, registro_ok, registro_degradado = transform_previo, True, True
                metodo_registro = "previo"

        params = transform.params if transform is not None else None
        contexto = {
            "frame": frame_id, "path": frame_path, "category": categoria,
            "mjd": mjd, "time_hours": float(time_hours),
            "time_estimated": bool(mjd is None),
            "fwhm": float(fwhm_frame), "is_blurred": bool(is_blurred),
            "registration_ok": bool(registro_ok),
            "registration_method": metodo_registro,
            "registration_degraded": bool(registro_degradado),
            "n_matches": int(n_puntos),
            "shift_x": float(params[0, 2]) if params is not None else None,
            "shift_y": float(params[1, 2]) if params is not None else None,
            "rotation_deg": (float(np.degrees(np.arctan2(params[1, 0], params[0, 0])))
                             if params is not None else None),
            "scale": (float(np.hypot(params[0, 0], params[1, 0]))
                      if params is not None else None),
        }
        ids_estrellas = list(fm.stars.keys())

        def entrada_historial(estado, detectada, x=None, y=None, flux=None,
                              sc=None, cand=None, x_pred=None, y_pred=None, roi=None):
            return {
                "x_pred": x_pred, "y_pred": y_pred, "roi_px": roi,
                "frame_id": frame_id, "categoria": categoria, "detectada": detectada,
                "x": x, "y": y, "flux": flux,
                "score_posicion": sc["score_posicion"] if sc else None,
                "score_geometria": sc["score_geometria"] if sc else None,
                "score_fotometria": sc["score_fotometria"] if sc else None,
                "score_historial": sc["score_historial"] if sc else None,
                "score_hibrido": sc["score_hibrido"] if sc else None,
                "estado": estado.value, "registro_degradado": registro_degradado,
                "desplazamiento_prediccion": cand["distance"] if cand else None,
                "fwhm_frame": fwhm_frame,
            }

        def fila_medicion(star_id, memory, estado, detectada, x, y, x_pred, y_pred,
                          roi, flux_sep, sc, cand, medido, metodo, diag=None):
            diag = diag or {}
            return {
                **contexto,
                "star_id": star_id,
                "is_study": star_id == self.study_id,
                "is_reference": star_id in self.reference_ids,
                "x_pixel": x, "y_pixel": y, "x_pred": x_pred, "y_pred": y_pred,
                "tracking_state": estado.value, "detected": bool(detectada),
                "aperture_radius": medido["aperture_radius"] if medido else None,
                "flux": medido["flux"] if medido else None,
                "flux_sep": flux_sep,
                "mag_instrumental": medido["mag_instrumental"] if medido else None,
                "snr": medido["snr"] if medido else None,
                "mag_error": medido["mag_error"] if medido else None,
                "mag_error_instrumental": medido["mag_error"] if medido else None,
                "measurement_method": metodo,
                "score_posicion": sc["score_posicion"] if sc else None,
                "score_geometria": sc["score_geometria"] if sc else None,
                "score_fotometria": sc["score_fotometria"] if sc else None,
                "score_historial": sc["score_historial"] if sc else None,
                "score_hibrido": sc["score_hibrido"] if sc else None,
                "desplazamiento_prediccion": cand["distance"] if cand else None,
                "roi_px": roi,
                "frames_consecutivos_perdido": memory.frames_consecutivos_perdido,
                # Diagnóstico: por qué se asoció o no (incluye el mejor candidato rechazado)
                "n_candidatos": diag.get("n_candidatos"),
                "mejor_score": diag.get("mejor_score"),
                "mejor_distancia": diag.get("mejor_distancia"),
                "motivo_no_deteccion": diag.get("motivo"),
            }

        resultado = {
            "registro_ok": registro_ok, "registro_degradado": registro_degradado,
            "metodo_registro": metodo_registro, "error_registro": error_registro, "n_puntos_registro": n_puntos,
            "transform": transform, "fwhm_frame": fwhm_frame,
            "n_fuentes_totales": len(sources_raw), "n_fuentes_reg": len(sources_reg),
            "n_fuentes_cand": len(sources_cand),
        }

        # Registro imposible y sin transformación previa: ninguna estrella asociada
        if not registro_ok:
            filas = []
            for star_id in ids_estrellas:
                memory = track_memories[star_id]
                estado = update_track_state(memory, False, max_lost)
                memory.historial.append(entrada_historial(estado, False))
                filas.append(fila_medicion(
                    star_id, memory, estado, False, None, None, None, None,
                    None, None, None, None, None, None,
                    diag={"motivo": "sin_registro"}))
            return {**resultado, "filas": filas, "n_detectadas": 0}

        # --- Pesos, ROI y umbral dependientes del seeing real (BLOQUE 6.1-C) ---
        pesos = pesos_adaptativos(
            cfg["pesos"], fwhm_frame=fwhm_frame, fwhm_referencia=self.fwhm_ref_seeing)
        roi_factor = (cfg["roi_factor_degradado"] if registro_degradado
                      else cfg["roi_factor"])
        umbral = umbral_adaptativo(
            cfg["umbral_score_minimo"], registro_degradado,
            cfg["factor_penalizacion_umbral"])

        # --- Candidatos, scores híbridos y asignación húngara (BLOQUES 4.x, 5.1-5.2) ---
        roi = float(fwhm_frame * roi_factor)
        asignacion: Dict[int, tuple] = {}
        scores_por_par: Dict[tuple, tuple] = {}
        candidatos: dict = {}
        col_asignada: Dict[int, int] = {}
        if len(sources_cand) > 0:
            candidatos, roi = get_candidates_for_frame(
                fm, transform, sources_cand, fwhm_frame, roi_factor)
            xy_pred_by_id = {sid: info["prediccion"] for sid, info in candidatos.items()}
            sources_xy = sources_cand[["x", "y"]].to_numpy(dtype=float)
            frame_tree = KDTree(sources_xy)

            cost = np.full((len(ids_estrellas), len(sources_cand)),
                           cfg["costo_sin_candidato"])
            for i, star_id in enumerate(ids_estrellas):
                for cand in candidatos[star_id]["candidatos"]:
                    sc = compute_hybrid_score(
                        star_id, cand, fm, xy_pred_by_id, frame_tree, sources_xy,
                        self.flujo_catalogo, roi, fm.k_vecinos, pesos,
                        track_memory=track_memories[star_id],
                        sigma_dist=cfg["sigma_dist_geometria"],
                        mag_tolerance=cfg["mag_tolerance"],
                        hist_n=cfg["historial_n_frames"],
                        hist_sigma=cfg["historial_sigma_flux_rel"],
                    )
                    scores_por_par[(star_id, cand["source_idx"])] = (sc, cand)
                    cost[i, cand["source_idx"]] = 1.0 - sc["score_hibrido"]

            fila_idx, col_idx = linear_sum_assignment(cost)
            self.debug_frames[frame_id] = {
                "roi": roi, "ids": list(ids_estrellas), "C": cost.copy(),
                "det_xy": sources_xy.copy(),
                "asignacion": list(zip(fila_idx.tolist(), col_idx.tolist())),
            }
            for i, j in zip(fila_idx, col_idx):
                col_asignada[ids_estrellas[i]] = int(j)
                costo = cost[i, j]
                score = 1.0 - costo
                if costo < cfg["costo_sin_candidato"] and score >= umbral:
                    asignacion[ids_estrellas[i]] = int(j)
        else:
            _, xy_catalogo = fm.get_catalog_positions()
            xy_pred_by_id = {sid: tuple(map(float, xy))
                             for sid, xy in zip(ids_estrellas, transform(xy_catalogo))}

        # --- Actualización de tracks, fotometría y filas de salida ---
        filas, n_detectadas = [], 0
        for star_id in ids_estrellas:
            memory = track_memories[star_id]
            x_pred, y_pred = xy_pred_by_id[star_id]
            sc = cand = None
            x = y = flux_sep = None
            detectada = star_id in asignacion
            if detectada:
                sc, cand = scores_por_par[(star_id, asignacion[star_id])]
                x, y, flux_sep = cand["x"], cand["y"], cand["flux"]
                n_detectadas += 1

            estado = update_track_state(memory, detectada, max_lost)
            memory.historial.append(entrada_historial(
                estado, detectada, x, y, flux_sep, sc, cand, x_pred, y_pred, roi))

            medido, metodo = None, None
            if star_id in ids_clave:
                if detectada:
                    medido = self._medir_seguro(
                        image, x, y, fwhm_frame, sky_std, blurred=is_blurred,
                        frame_id=frame_id, star_id=star_id)
                    metodo = "deteccion"
                elif is_blurred or cfg["medir_no_asociadas_en_prediccion"]:
                    x, y = self._refine_centroid(image, x_pred, y_pred, fwhm_frame)
                    medido = self._medir_seguro(
                        image, x, y, fwhm_frame, sky_std, blurred=is_blurred,
                        frame_id=frame_id, star_id=star_id)
                    metodo = (
                        "apertura_predicha_borrosa"
                        if is_blurred else "posicion_predicha"
                    )

            cands = candidatos[star_id]["candidatos"] if candidatos else []
            ids_cand = {c["source_idx"] for c in cands}
            if detectada:
                motivo = None
            elif not len(sources_cand):
                motivo = "sin_fuentes"
            elif not cands:
                motivo = "sin_candidatos_en_ROI"
            elif col_asignada.get(star_id) in ids_cand:
                motivo = "score_bajo_umbral"
            else:
                motivo = "candidatos_tomados_por_otra_estrella"
            diag = {
                "n_candidatos": len(cands),
                "mejor_score": max(
                    (scores_por_par[(star_id, i)][0]["score_hibrido"] for i in ids_cand),
                    default=None),
                "mejor_distancia": cands[0]["distance"] if cands else None,
                "motivo": motivo,
            }

            x_out = x if x is not None else x_pred
            y_out = y if y is not None else y_pred
            filas.append(fila_medicion(
                star_id, memory, estado, detectada, x_out, y_out, x_pred, y_pred,
                roi, flux_sep, sc, cand, medido, metodo, diag))

        return {**resultado, "filas": filas, "n_detectadas": n_detectadas}

    # ------------------------------------------------------------------
    # Bucle principal (BLOQUES 6.2 y 6.3)
    # ------------------------------------------------------------------
    def run(
        self,
        frame_paths: list[str],
        frame_categories: dict[str, str] | None = None,
    ) -> list[dict]:
        if not frame_paths:
            raise ValueError("Selecciona al menos un frame para procesar")

        self._preparar_referencia()
        fm = self.field_model

        report_times = self._load_report_times()
        original_order = {
            os.path.normcase(os.path.abspath(path)): index
            for index, path in enumerate(frame_paths)
        }
        frame_info = []
        for frame_path in frame_paths:
            absolute_path = os.path.abspath(frame_path)
            try:
                header = fits.getheader(absolute_path)
                mjd = self._timestamp(header)
            except (OSError, ValueError, TypeError):
                mjd = None
            if mjd is None:
                mjd = report_times.get(os.path.basename(frame_path).casefold())
            frame_info.append((absolute_path, mjd))
        frame_info.sort(key=lambda item: (
            item[1] is None,
            item[1] if item[1] is not None
            else original_order[os.path.normcase(item[0])],
        ))
        valid_times = [mjd for _, mjd in frame_info if mjd is not None]
        first_mjd = min(valid_times) if valid_times else None
        category_lookup = {
            os.path.normcase(os.path.abspath(path)): str(category).strip().casefold()
            for path, category in (frame_categories or {}).items()
        }
        categorias = [
            category_lookup.get(os.path.normcase(path), "sin_clasificar")
            for path, _ in frame_info
        ]

        self.track_memories = crear_track_memories(fm)
        self.max_frames_perdido = self._derivar_max_frames_perdido(categorias)
        self.log_frames = []
        self.debug_frames = {}

        measurements: list[dict] = []
        target_rows: list[dict] = []
        previous_time_hours = 0.0
        ultimo_transform_valido = None

        for frame_index, (frame_path, mjd) in enumerate(frame_info):
            category = categorias[frame_index]
            time_hours = (
                (mjd - first_mjd) * 24.0
                if mjd is not None and first_mjd is not None
                else previous_time_hours + (1.0 / 60.0 if frame_index else 0.0)
            )
            previous_time_hours = time_hours
            base_row = {
                "frame": os.path.basename(frame_path),
                "path": frame_path,
                "category": category,
                "mjd": mjd,
                "time_hours": float(time_hours),
                "time_estimated": mjd is None,
                "flux": None,
                "mag": None,
                "mag_differential": None,
                "mag_instrumental": None,
                "mag_error": None,
                "mag_error_instrumental": None,
                "error_complete": False,
                "normalized_flux": None,
                "transmission": None,
                "sigma_transmission": None,
                "snr_threshold": None,
                "median_target_flux": None,
                "reference_median_source": "",
                "zp": None,
                "zp_error": None,
                "n_refs": 0,
                "reference_ids_used": "",
                "n_matches": 0,
                "n_detected": 0,
                "n_field_stars": fm.n_total,
                "completeness": 0.0,
                "fwhm": None,
                "seeing_ratio": None,
                "association_score": None,
                "aperture_radius": None,
                "snr": None,
                "tracking_state": "error",
                "measurement_method": None,
                "registration_ok": False,
                "registration_method": None,
                "registration_degraded": False,
                "registration_error": None,
                "shift_x": None,
                "shift_y": None,
                "rotation_deg": None,
                "scale": None,
                "curve_eligible": False,
                "status": "No procesado",
            }
            try:
                image, header = self._read_fits(frame_path)
                if mjd is None:
                    base_row["mjd"] = self._timestamp(header)
                    if base_row["mjd"] is None:
                        base_row["mjd"] = report_times.get(
                            os.path.basename(frame_path).casefold()
                        )
                base_row["time_estimated"] = base_row["mjd"] is None

                resultado = self._procesar_frame(
                    frame_path, image, category, base_row["mjd"], time_hours,
                    self.track_memories, ultimo_transform_valido,
                )
                # El transform previo solo se actualiza con registros directos,
                # para no encadenar repliegues sobre repliegues (BLOQUE 6.3).
                if resultado["registro_ok"] and not resultado["registro_degradado"]:
                    ultimo_transform_valido = resultado["transform"]

                filas = resultado["filas"]
                measurements.extend(filas)
                estudio = next(r for r in filas if r["star_id"] == self.study_id)
                n_det = resultado["n_detectadas"]
                fwhm_frame = resultado["fwhm_frame"]

                base_row.update({
                    "flux": estudio["flux"],
                    "mag_instrumental": estudio["mag_instrumental"],
                    "snr": estudio["snr"],
                    "mag_error": estudio["mag_error"],
                    "aperture_radius": estudio["aperture_radius"],
                    "n_matches": resultado["n_puntos_registro"],
                    "n_detected": n_det,
                    "completeness": n_det / fm.n_total if fm.n_total else 0.0,
                    "fwhm": float(fwhm_frame),
                    "seeing_ratio": float(fwhm_frame / self.fwhm_ref_seeing),
                    "association_score": estudio["score_hibrido"],
                    "tracking_state": estudio["tracking_state"],
                    "measurement_method": estudio["measurement_method"],
                    "registration_ok": resultado["registro_ok"],
                    "registration_method": resultado["metodo_registro"],
                    "registration_degraded": resultado["registro_degradado"],
                    "registration_error": resultado["error_registro"],
                    "shift_x": estudio["shift_x"],
                    "shift_y": estudio["shift_y"],
                    "rotation_deg": estudio["rotation_deg"],
                    "scale": estudio["scale"],
                    "status": estudio["tracking_state"],
                })
                self.log_frames.append({
                    "frame_id": base_row["frame"], "categoria": category,
                    "registro_ok": resultado["registro_ok"],
                    "registro_degradado": resultado["registro_degradado"],
                    "n_puntos_registro": resultado["n_puntos_registro"],
                    "n_detectadas": n_det, "error": resultado["error_registro"],
                })
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                base_row["registration_error"] = error
                base_row["status"] = f"Error procesando el frame: {error}"
                self.log_frames.append({
                    "frame_id": base_row["frame"], "categoria": category, "error": error,
                })
                for star_id in fm.stars:
                    measurements.append({
                        "frame": base_row["frame"], "path": frame_path,
                        "category": category, "mjd": base_row["mjd"],
                        "time_hours": float(time_hours), "star_id": star_id,
                        "time_estimated": base_row["time_estimated"],
                        "is_study": star_id == self.study_id,
                        "is_reference": star_id in self.reference_ids,
                        "x_pixel": None, "y_pixel": None,
                        "tracking_state": "error", "detected": False,
                        "is_blurred": category != "buenas",
                        "flux": None, "snr": None, "mag_instrumental": None,
                        "mag_error": None, "mag_error_instrumental": None,
                        "aperture_radius": None,
                    })
            target_rows.append(base_row)

        self.measurement_rows = measurements
        self._apply_differential_photometry(
            measurements, target_rows, self.reference_ids, self.study_id
        )
        for row in target_rows:
            state = row["tracking_state"]
            if row["status"].startswith("Error procesando"):
                continue
            if row["mag"] is not None:
                row["status"] = (
                    f"OK ({state})"
                    + ("; fotometría estimada en frame borroso"
                       if row["measurement_method"]
                       == "apertura_predicha_borrosa" else "")
                    + ("; registro degradado" if row["registration_degraded"] else "")
                    + ("; incertidumbre elevada"
                       if row["category"] not in ("buenas", "sin_clasificar") else "")
                    + ("; error de transmisión no disponible"
                       if row["curve_eligible"]
                       and not row["error_complete"] else "")
                    + ("; tiempo estimado"
                       if row.get("time_estimated") else "")
                )
            elif not row["registration_ok"]:
                row["status"] = "Registro fallido (sin transformación previa)"
            elif state in ("nuevo", "ocluido", "perdido"):
                row["status"] = f"{state} (sin asociación fiable)"
            else:
                row["status"] = (
                    f"{state}; fuera de la curva diferencial "
                    "(S/R o referencias insuficientes)"
                )
        return target_rows

    @staticmethod
    def _quality_group(category: str | None) -> str:
        normalized = str(category or "").strip().casefold()
        if normalized in {"buenas", "buena", "good", "good_frames"}:
            return "good"
        if normalized in {
            "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
            "blurred", "bad", "poor",
        }:
            return "poor"
        return "unknown"

    @classmethod
    def _curve_points(cls, results: list[dict]) -> list[tuple[int, dict]]:
        return [
            (index, row)
            for index, row in enumerate(results)
            if isinstance(row.get("flux"), (int, float))
            and math.isfinite(row["flux"])
        ]

    # Magnitud que se grafica: "mag" (magnitud diferencial vs. MJD, por defecto)
    # o "flux" (flujo neto integrado instrumental en ADU).
    CURVE_QUANTITY = "mag"

    @staticmethod
    def curve_subtitle(reference_path: str | None, n_references: int) -> str | None:
        name = os.path.basename(reference_path or "")
        return f"{name} · {n_references} referencias" if name else None

    @classmethod
    def _curve_title(cls, study_id: int | None) -> str:
        base = (
            "Curva de luz instrumental"
            if cls.CURVE_QUANTITY == "flux" else "Curva de luz"
        )
        if study_id is None:
            return base
        return f"{base} · Estrella de estudio #{study_id}"

    @classmethod
    def _differential_title(cls, study_id: int | None) -> str:
        base = "Curva de luz diferencial"
        if study_id is None:
            return base
        return f"{base} · Estrella de estudio #{study_id}"

    @classmethod
    def _plot(
        cls,
        results: list[dict],
        study_id: int | None = None,
        subtitle: str | None = None,
    ) -> go.Figure:
        figure = light_curve_plot.build_plotly_figure(
            results,
            title=cls._curve_title(study_id),
            subtitle=subtitle,
            quantity=cls.CURVE_QUANTITY,
        )
        if figure is None:  # sin mediciones: figura vacía, pero con fondo claro
            figure = go.Figure()
            figure.update_layout(
                template="plotly_white",
                paper_bgcolor="white",
                plot_bgcolor="white",
                title=cls._curve_title(study_id),
            )
        return figure

    @classmethod
    def curve_png_bytes(
        cls,
        results: list[dict],
        study_id: int | None = None,
        subtitle: str | None = None,
        dpi: int = 160,
    ) -> bytes:
        png = light_curve_plot.render_png(
            results,
            dpi=dpi,
            title=cls._curve_title(study_id),
            subtitle=subtitle,
            quantity=cls.CURVE_QUANTITY,
        )
        if png is None:
            raise ValueError("No hay mediciones válidas para graficar")
        return png

    @classmethod
    def differential_png_bytes(
        cls,
        results: list[dict],
        measurements: list[dict] | None = None,
        study_id: int | None = None,
        subtitle: str | None = None,
        dpi: int = 160,
    ) -> bytes:
        """PNG de la curva diferencial de dos paneles (app y disco)."""
        png = light_curve_plot.render_differential_png(
            results,
            dpi=dpi,
            measurements=measurements,
            study_id=study_id,
            title=cls._differential_title(study_id),
            subtitle=subtitle,
        )
        if png is None:
            raise ValueError("No hay mediciones válidas para graficar")
        return png

    @classmethod
    def _plot_png_bytes(
        cls,
        results: list[dict],
        study_id: int | None = None,
        subtitle: str | None = None,
    ) -> bytes:
        """PNG de alta resolución para el informe PDF."""
        return cls.curve_png_bytes(results, study_id, subtitle, dpi=200)

    @classmethod
    def export_html(
        cls,
        results: list[dict],
        output_dir: str,
        study_id: int | None = None,
        subtitle: str | None = None,
    ) -> str:
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, "curva_luz_interactiva.html")
        light_curve_plot.save_plotly_html(
            cls._plot(results, study_id, subtitle), path
        )
        return path

    @staticmethod
    def export_csv(results: list[dict], output_dir: str) -> str:
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, "resultados_tracking.csv")
        pd.DataFrame(results).to_csv(path, index=False)
        return path

    @staticmethod
    def export_measurements_csv(
        measurements: list[dict], output_dir: str
    ) -> str:
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, "mediciones_estrellas_tracking.csv")
        pd.DataFrame(measurements).to_csv(path, index=False)
        return path

    @classmethod
    def _reference_plot_buffer(
        cls, reference_path: str, selected_stars: list[dict]
    ) -> tuple[BytesIO, fits.Header]:
        image, header = cls._read_fits(reference_path)
        lower, upper = np.nanpercentile(image, [1.0, 99.7])
        if not np.isfinite(lower) or not np.isfinite(upper) or upper <= lower:
            lower, upper = float(np.nanmin(image)), float(np.nanmax(image))

        figure, axis = plt.subplots(figsize=(8.5, 4.8), facecolor="white")
        axis.imshow(
            image,
            origin="lower",
            cmap="gray",
            vmin=lower,
            vmax=upper,
            interpolation="nearest",
        )
        for star in selected_stars:
            x, y = star.get("x"), star.get("y")
            if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                continue
            role = str(star.get("role", ""))
            is_study = role == "estudio"
            color = "#e5484d" if is_study else "#21b6a8"
            axis.scatter(
                [x],
                [y],
                marker="*"
                if is_study
                else "o",
                s=180 if is_study else 105,
                facecolors=color if is_study else "none",
                edgecolors="#ffffff" if is_study else color,
                linewidths=1.8,
                zorder=5 if is_study else 4,
            )
            axis.annotate(
                str(star.get("id", "")),
                (x, y),
                xytext=(8, 8),
                textcoords="offset points",
                color="#ffffff",
                fontsize=9,
                weight="bold",
                bbox={
                    "boxstyle": "round,pad=0.2",
                    "fc": "#172b3f",
                    "ec": color,
                    "lw": 0.8,
                    "alpha": 0.96,
                },
                zorder=6,
            )

        axis.scatter(
            [], [], marker="*", s=120, color="#e5484d", label="Estrella de estudio"
        )
        axis.scatter(
            [],
            [],
            marker="o",
            s=75,
            facecolors="none",
            edgecolors="#21b6a8",
            linewidths=1.5,
            label="Estrellas de referencia",
        )
        axis.set_title(
            "Campo de referencia y estrellas seleccionadas",
            color="#17324d",
            fontsize=13,
            fontweight="bold",
            pad=12,
        )
        axis.set_xlabel("X (píxeles)", color="#334155")
        axis.set_ylabel("Y (píxeles)", color="#334155")
        axis.tick_params(colors="#334155", labelsize=8)
        axis.legend(
            loc="upper right",
            fontsize=9,
            frameon=True,
            facecolor="white",
            edgecolor="#cbd5e1",
            framealpha=0.96,
            labelcolor="#334155",
        )
        axis.grid(color="#64748b", alpha=0.18, linewidth=0.5)
        axis.set_aspect("equal", adjustable="box")
        figure.tight_layout()
        image_buffer = BytesIO()
        figure.savefig(
            image_buffer,
            format="png",
            dpi=200,
            bbox_inches="tight",
            facecolor="white",
        )
        plt.close(figure)
        image_buffer.seek(0)
        return image_buffer, header

    @staticmethod
    def _report_number(value, digits: int = 3, suffix: str = "") -> str:
        if isinstance(value, (int, float)) and math.isfinite(value):
            return f"{value:.{digits}f}{suffix}"
        return "No disponible"

    @classmethod
    def _report_field_coverage(
        cls, header: fits.Header | None, image_shape
    ) -> tuple[str, str, str]:
        if not isinstance(image_shape, (tuple, list)) or len(image_shape) < 2:
            pixel_size = "No disponible"
            angular_size = "No disponible"
            center = "No disponible"
        else:
            height, width = image_shape[-2:]
            pixel_size = f"{width} x {height} px"
            angular_size = "No disponible (WCS celeste ausente)"
            center = "No disponible"

        if header is None or pixel_size == "No disponible":
            return pixel_size, angular_size, center

        try:
            wcs = WCS(header, naxis=2)
            if not wcs.has_celestial:
                return pixel_size, angular_size, center

            height, width = image_shape[-2:]
            x_edges = [-0.5, width - 0.5]
            y_edges = [-0.5, height - 0.5]
            corners = wcs.pixel_to_world(
                [x_edges[0], x_edges[1], x_edges[1], x_edges[0]],
                [y_edges[0], y_edges[0], y_edges[1], y_edges[1]],
            )
            horizontal = max(
                corners[0].separation(corners[1]).to_value("arcmin"),
                corners[3].separation(corners[2]).to_value("arcmin"),
            )
            vertical = max(
                corners[0].separation(corners[3]).to_value("arcmin"),
                corners[1].separation(corners[2]).to_value("arcmin"),
            )
            center_world = wcs.pixel_to_world(
                (width - 1) / 2, (height - 1) / 2
            )
            angular_size = f"{horizontal:.2f} x {vertical:.2f} arcmin"
            center = (
                f"{center_world.ra.deg:.6f}° / "
                f"{center_world.dec.deg:.6f}°"
            )
        except (TypeError, ValueError, WcsError):
            angular_size = "No disponible (WCS no válido)"

        return pixel_size, angular_size, center

    @classmethod
    def _report_time_coverage(cls, results: list[dict]) -> tuple[str, str, str]:
        mjds = [
            float(row["mjd"])
            for row in results
            if isinstance(row.get("mjd"), (int, float))
            and math.isfinite(row["mjd"])
        ]
        if not mjds:
            return "No disponible", "No disponible", "No disponible"
        start, end = min(mjds), max(mjds)
        elapsed_days = end - start
        elapsed = (
            f"{elapsed_days:.4f} días ({elapsed_days * 24:.2f} h)"
            if len(mjds) > 1
            else "Un instante"
        )
        return elapsed, f"{start:.5f}", f"{end:.5f}"

    @staticmethod
    def _report_status(row: dict) -> str:
        state = str(row.get("tracking_state") or "")
        has_measurement = (
            isinstance(row.get("mag"), (int, float))
            and math.isfinite(row["mag"])
        )
        if has_measurement:
            method = row.get("measurement_method")
            label = (
                "Fotometría estimada"
                if method == "apertura_predicha_borrosa"
                else "Medida"
            )
            return f"{label} · {state}" if state else label
        if not row.get("registration_ok", True):
            return "Sin registro"
        if state in {"nuevo", "ocluido", "perdido"}:
            return f"Sin asociación · {state}"
        return "Sin magnitud · revisar S/R y referencias"

    @classmethod
    def build_pdf(
        cls,
        results: list[dict],
        study_id: int,
        report_metadata: dict | None = None,
        measurements: list[dict] | None = None,
    ) -> bytes:
        valid = [
            row for row in results
            if isinstance(row.get("mag"), (int, float))
            and math.isfinite(row["mag"])
        ]
        if not valid:
            raise ValueError("No hay mediciones válidas para crear el informe")

        metadata = report_metadata or {}
        selected_stars = metadata.get("selected_stars", [])
        target = next(
            (
                star for star in selected_stars
                if star.get("id") == study_id or star.get("role") == "estudio"
            ),
            {},
        )
        buffer = BytesIO()
        document = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=14 * mm,
            leftMargin=14 * mm,
            topMargin=11 * mm,
            bottomMargin=11 * mm,
        )
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(
            name="TrackingReportTitle",
            parent=styles["Title"],
            alignment=TA_CENTER,
            textColor=colors.HexColor("#17324d"),
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=22,
            spaceAfter=1.5 * mm,
        ))
        styles.add(ParagraphStyle(
            name="TrackingSection",
            parent=styles["Heading2"],
            textColor=colors.HexColor("#17324d"),
            fontSize=12,
            leading=15,
            spaceBefore=1.5 * mm,
            spaceAfter=1.5 * mm,
        ))
        styles.add(ParagraphStyle(
            name="TrackingMeta",
            parent=styles["BodyText"],
            textColor=colors.HexColor("#182536"),
            fontSize=8.5,
            leading=11,
        ))
        styles.add(ParagraphStyle(
            name="TrackingSmall",
            parent=styles["BodyText"],
            textColor=colors.HexColor("#26364a"),
            fontSize=8,
            leading=10,
        ))
        styles.add(ParagraphStyle(
            name="TrackingStatus",
            parent=styles["BodyText"],
            textColor=colors.HexColor("#182536"),
            fontSize=7.2,
            leading=8.5,
        ))
        styles.add(ParagraphStyle(
            name="TrackingTableCell",
            parent=styles["BodyText"],
            textColor=colors.HexColor("#182536"),
            fontSize=7,
            leading=8.2,
        ))
        styles.add(ParagraphStyle(
            name="TrackingMetricLabel",
            parent=styles["BodyText"],
            textColor=colors.white,
            fontName="Helvetica-Bold",
            fontSize=7.4,
            leading=8.5,
        ))
        styles.add(ParagraphStyle(
            name="TrackingMetricValue",
            parent=styles["BodyText"],
            textColor=colors.HexColor("#182536"),
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=9,
        ))

        good_rows = [
            row for row in results
            if cls._quality_group(row.get("category")) == "good"
        ]
        poor_rows = [
            row for row in results
            if cls._quality_group(row.get("category")) == "poor"
        ]

        good_valid = sum(
            isinstance(row.get("mag"), (int, float))
            and math.isfinite(row["mag"])
            for row in good_rows
        )
        poor_valid = sum(
            isinstance(row.get("mag"), (int, float))
            and math.isfinite(row["mag"])
            for row in poor_rows
        )
        good_count = len(good_rows)
        poor_count = len(poor_rows)
        unknown_count = sum(
            cls._quality_group(row.get("category")) == "unknown"
            for row in results
        )
        no_measurement = len(results) - len(valid)
        fwhm_values = [
            row["fwhm"] for row in results
            if isinstance(row.get("fwhm"), (int, float))
            and math.isfinite(row["fwhm"])
        ]
        snr_values = [
            row["snr"] for row in valid
            if isinstance(row.get("snr"), (int, float))
            and math.isfinite(row["snr"])
        ]
        error_values = [
            row["mag_error"] for row in valid
            if isinstance(row.get("mag_error"), (int, float))
            and math.isfinite(row["mag_error"])
        ]
        magnitudes = [float(row["mag"]) for row in valid]
        elapsed, start_mjd, end_mjd = cls._report_time_coverage(results)

        story = [
            Paragraph(
                "Informe científico de seguimiento fotométrico",
                styles["TrackingReportTitle"],
            ),
            Paragraph(
                f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')} "
                f"&nbsp;&nbsp;|&nbsp;&nbsp; Estrella de estudio #{study_id}",
                styles["TrackingMeta"],
            ),
            Spacer(1, 2 * mm),
        ]

        ra_text = cls._report_number(target.get("ra"), 6, "°")
        dec_text = cls._report_number(target.get("dec"), 6, "°")
        reference_buffer = None
        header = None
        reference_path = metadata.get("reference_path")
        if reference_path and os.path.isfile(reference_path):
            reference_buffer, header = cls._reference_plot_buffer(
                reference_path, selected_stars
            )
        pixel_size, angular_size, field_center = cls._report_field_coverage(
            header, metadata.get("reference_shape")
        )
        exposure = header.get("EXPTIME") if header is not None else None
        filter_name = header.get("FILTER") if header is not None else None
        object_name = header.get("OBJECT") if header is not None else None
        observation_data = [
            [
                Paragraph("<b>Objeto</b>", styles["TrackingTableCell"]),
                Paragraph(
                    escape(str(object_name or "No disponible")),
                    styles["TrackingTableCell"],
                ),
                Paragraph("<b>Filtro</b>", styles["TrackingTableCell"]),
                Paragraph(
                    escape(str(filter_name or "No disponible")),
                    styles["TrackingTableCell"],
                ),
            ],
            [
                Paragraph("<b>Objetivo</b>", styles["TrackingTableCell"]),
                Paragraph(f"Estrella #{study_id}", styles["TrackingTableCell"]),
                Paragraph("<b>RA / Dec objetivo</b>", styles["TrackingTableCell"]),
                Paragraph(
                    f"{ra_text} / {dec_text}", styles["TrackingTableCell"]
                ),
            ],
            [
                Paragraph("<b>Centro WCS</b>", styles["TrackingTableCell"]),
                Paragraph(field_center, styles["TrackingTableCell"]),
                Paragraph("<b>Cobertura angular</b>", styles["TrackingTableCell"]),
                Paragraph(angular_size, styles["TrackingTableCell"]),
            ],
            [
                Paragraph("<b>Imagen de referencia</b>", styles["TrackingTableCell"]),
                Paragraph(
                    escape(os.path.basename(reference_path or "") or "No disponible"),
                    styles["TrackingTableCell"],
                ),
                Paragraph("<b>Tamaño</b>", styles["TrackingTableCell"]),
                Paragraph(pixel_size, styles["TrackingTableCell"]),
            ],
            [
                Paragraph("<b>Exposición</b>", styles["TrackingTableCell"]),
                Paragraph(
                    cls._report_number(exposure, 2, " s"),
                    styles["TrackingTableCell"],
                ),
                Paragraph("<b>Estrellas de referencia</b>", styles["TrackingTableCell"]),
                Paragraph(
                    str(sum(star.get("role") == "referencia" for star in selected_stars)),
                    styles["TrackingTableCell"],
                ),
            ],
            [
                Paragraph("<b>Estrellas en catálogo</b>", styles["TrackingTableCell"]),
                Paragraph(
                    str(metadata.get("n_total", "No disponible")),
                    styles["TrackingTableCell"],
                ),
                Paragraph("<b>FWHM catálogo / referencia</b>", styles["TrackingTableCell"]),
                Paragraph(
                    f"{cls._report_number(metadata.get('fwhm_catalog'), 2)} / "
                    f"{cls._report_number(metadata.get('fwhm_reference'), 2)} px",
                    styles["TrackingTableCell"],
                ),
            ],
        ]
        observation_table = Table(
            observation_data,
            colWidths=[35 * mm, 98 * mm, 38 * mm, 98 * mm],
        )
        observation_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#edf3f7")),
            ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#edf3f7")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c4d0dc")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.extend([
            Paragraph("Objetivo y área de observación", styles["TrackingSection"]),
            observation_table,
            Spacer(1, 2 * mm),
            Paragraph("Resumen de mediciones", styles["TrackingSection"]),
        ])

        stats_data = [[
            "Frames procesados", str(len(results)),
            "Mediciones válidas", str(len(valid)),
        ], [
            "Frames buenos", f"{good_count} ({good_valid} medidos)",
            "Frames borrosos / malos", f"{poor_count} ({poor_valid} medidos)",
        ], [
            "Frames sin clasificar", str(unknown_count),
            "Frames sin medición", str(no_measurement),
        ], [
            "Duración total (inicio-fin)", elapsed,
            "MJD inicial / final", f"{start_mjd} / {end_mjd}",
        ], [
            "Magnitud diferencial media",
            cls._report_number(float(np.mean(magnitudes)), 4, " mag"),
            "Desviación estándar",
            cls._report_number(float(np.std(magnitudes)), 4, " mag"),
        ], [
            "Amplitud de magnitud",
            cls._report_number(max(magnitudes) - min(magnitudes), 4, " mag"),
            "Error mediano",
            cls._report_number(float(np.median(error_values)), 4, " mag")
            if error_values else "No disponible",
        ], [
            "FWHM mediano",
            cls._report_number(float(np.median(fwhm_values)), 2, " px")
            if fwhm_values else "No disponible",
            "S/R mediano",
            cls._report_number(float(np.median(snr_values)), 1)
            if snr_values else "No disponible",
        ]]
        stats_table = Table(
            [
                [
                    Paragraph(str(cell), styles["TrackingMetricLabel"])
                    if column in (0, 2)
                    else Paragraph(str(cell), styles["TrackingMetricValue"])
                    for column, cell in enumerate(row)
                ]
                for row in stats_data
            ],
            colWidths=[42 * mm, 92.5 * mm, 42 * mm, 92.5 * mm],
        )
        stats_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#17324d")),
            ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#17324d")),
            ("BACKGROUND", (1, 0), (1, -1), colors.HexColor("#edf3f7")),
            ("BACKGROUND", (3, 0), (3, -1), colors.HexColor("#edf3f7")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c4d0dc")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.extend([stats_table, Spacer(1, 2 * mm)])

        n_references = sum(
            star.get("role") == "referencia" for star in selected_stars
        )
        visual_buffer = BytesIO(cls._plot_png_bytes(
            results,
            study_id,
            subtitle=cls.curve_subtitle(
                metadata.get("reference_path"), n_references
            ),
        ))
        plot_width = 245 * mm
        plot_height = plot_width * light_curve_plot.ASPECT
        story.extend([
            PageBreak(),
            Paragraph("Campo estelar de referencia", styles["TrackingSection"]),
            Paragraph(
                "<b>Figura 1.</b> Vista del área observada en píxeles. La estrella "
                "de estudio se marca en rojo y las estrellas de comparación en turquesa.",
                styles["TrackingSmall"],
            ),
            Spacer(1, 1 * mm),
        ])
        if reference_buffer is not None:
            reference_buffer.seek(0)
            story.append(Image(
                reference_buffer,
                width=190 * mm,
                height=107.3 * mm,
                hAlign="CENTER",
            ))
        else:
            story.append(Paragraph(
                "Imagen de referencia no disponible para este análisis.",
                styles["TrackingMeta"],
            ))
        if cls.CURVE_QUANTITY == "flux":
            curve_title = "Curva de luz instrumental"
            curve_intro = (
                "Cada punto representa el flujo neto integrado de la estrella de "
                "estudio en un fotograma, en orden cronológico. Las barras de error "
                "no se dibujan para evitar el solapamiento de puntos."
            )
            fig_caption = (
                f"<b>Figura 2.</b> Curva de luz instrumental de la estrella de "
                f"estudio #{study_id}; el eje vertical muestra flujo neto "
                f"integrado (ADU)."
            )
        else:
            curve_title = "Curva de luz diferencial"
            curve_intro = (
                "Cada punto es la magnitud diferencial de la estrella de estudio en "
                "un fotograma, respecto a las estrellas de comparación, en orden "
                "cronológico. El eje vertical está invertido: los puntos más altos "
                "corresponden a mayor brillo. Las barras de error no se dibujan para "
                "evitar el solapamiento de puntos; el error mediano figura en el "
                "encabezado de la figura y el error de cada medición en la Tabla 1."
            )
            fig_caption = (
                f"<b>Figura 2.</b> Curva de luz diferencial de la estrella de "
                f"estudio #{study_id}; el eje vertical muestra la magnitud "
                f"diferencial (mag)."
            )
        legend_note = (
            "Calidad de imagen: verde = buena (apta); naranja = borrosa (degradada); "
            "gris = sin clasificar. La línea discontinua azul marca la mediana, la "
            "banda sombreada la dispersión ±1σ de las mediciones y la línea gris una "
            "tendencia de mediana móvil, solo como guía visual."
        )
        diff_buffer = None
        if measurements:
            try:
                diff_buffer = BytesIO(cls.differential_png_bytes(
                    results,
                    measurements,
                    study_id,
                    subtitle=cls.curve_subtitle(
                        metadata.get("reference_path"), n_references
                    ),
                    dpi=200,
                ))
            except Exception:
                diff_buffer = None

        story.extend([
            PageBreak(),
            Paragraph(curve_title, styles["TrackingSection"]),
            Paragraph(curve_intro, styles["TrackingSmall"]),
            Spacer(1, 2 * mm),
            Image(visual_buffer, width=plot_width, height=plot_height),
            Spacer(1, 2 * mm),
            Paragraph(fig_caption, styles["TrackingSmall"]),
            Spacer(1, 1 * mm),
            Paragraph(legend_note, styles["TrackingSmall"]),
        ])
        if diff_buffer is not None:
            diff_width = 190 * mm
            diff_height = diff_width * light_curve_plot.DIFF_ASPECT
            story.extend([
                PageBreak(),
                KeepTogether([
                    Paragraph(
                        "Curva diferencial y estabilidad de las estrellas",
                        styles["TrackingSection"],
                    ),
                    Paragraph(
                        f"<b>Figura 3.</b> Panel superior: curva de luz diferencial "
                        f"de la estrella de estudio #{study_id}. Panel inferior: "
                        "magnitud instrumental de la estrella de estudio y de cada "
                        "referencia menos su propia mediana; el cero marca la mediana "
                        "de cada estrella y la dispersión de cada serie resume su "
                        "estabilidad.",
                        styles["TrackingSmall"],
                    ),
                    Spacer(1, 1.5 * mm),
                    Image(
                        diff_buffer,
                        width=diff_width,
                        height=diff_height,
                        hAlign="CENTER",
                    ),
                ]),
            ])
        story.extend([
            PageBreak(),
            Paragraph("Resultados por frame", styles["TrackingSection"]),
            Paragraph(
                "<b>Tabla 1.</b> La categoría representa la calidad de imagen asignada durante la "
                "clasificación. Los cuadros de calidad baja se conservan en la tabla "
                "para mantener la trazabilidad; interprete sus medidas junto con el "
                "estado y la incertidumbre. La duración informada es el intervalo entre "
                "el primer y el último MJD, no la suma de los tiempos de exposición.",
                styles["TrackingSmall"],
            ),
            Spacer(1, 2 * mm),
        ])

        table_data = [[
            "Frame", "Calidad", "MJD", "Mag. diferencial",
            "Error", "FWHM (px)", "S/R", "Detectadas", "Estado",
        ]]
        category_styles = []
        quality_colors = {
            "good": ("#dff3ea", "#17664f"),
            "poor": ("#fff0d6", "#9a5700"),
            "unknown": ("#e9edf2", "#49586b"),
        }
        for row_index, row in enumerate(results, start=1):
            group = cls._quality_group(row.get("category"))
            category_label, category_color = quality_colors[group]
            category_text = {
                "good": "BUENA",
                "poor": "BORROSA / MALA",
                "unknown": "SIN CLASIFICAR",
            }[group]
            table_data.append([
                Paragraph(escape(str(row.get("frame", "-"))), styles["TrackingTableCell"]),
                Paragraph(
                    f'<font color="{category_color}"><b>{category_text}</b></font>',
                    styles["TrackingTableCell"],
                ),
                cls._report_number(row.get("mjd"), 5),
                cls._report_number(row.get("mag"), 4),
                cls._report_number(row.get("mag_error"), 4),
                cls._report_number(row.get("fwhm"), 2),
                cls._report_number(row.get("snr"), 1),
                f"{row.get('n_detected', 0)}/{row.get('n_field_stars', 0)}",
                Paragraph(
                    escape(cls._report_status(row)),
                    styles["TrackingStatus"],
                ),
            ])
            category_styles.append(
                ("BACKGROUND", (1, row_index), (1, row_index),
                 colors.HexColor(category_label))
            )

        table = LongTable(
            table_data,
            repeatRows=1,
            colWidths=[
                49 * mm, 25 * mm, 23 * mm, 23 * mm, 18 * mm,
                19 * mm, 16 * mm, 23 * mm, 73 * mm,
            ],
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17324d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#182536")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c4d0dc")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                colors.white, colors.HexColor("#f3f6f9")
            ]),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTSIZE", (0, 1), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            *category_styles,
        ]))
        story.append(table)

        def draw_page(canvas, doc):
            page_width, _ = landscape(A4)
            canvas.saveState()
            canvas.setStrokeColor(colors.HexColor("#cbd5e1"))
            canvas.setLineWidth(0.5)
            canvas.line(14 * mm, 8 * mm, page_width - 14 * mm, 8 * mm)
            canvas.setFillColor(colors.HexColor("#334155"))
            canvas.setFont("Helvetica", 7)
            canvas.drawString(
                14 * mm, 5 * mm, "INFORME DE FOTOMETRÍA | SEGUIMIENTO"
            )
            canvas.drawRightString(
                page_width - 14 * mm, 5 * mm, f"Página {doc.page}"
            )
            canvas.restoreState()

        document.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
        return buffer.getvalue()