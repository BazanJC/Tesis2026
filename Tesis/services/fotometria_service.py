import os
import io
import base64
import logging
import warnings
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.patches import Circle
from matplotlib.lines import Line2D
from matplotlib.colors import Normalize

from scipy.ndimage import gaussian_filter1d

from astropy.io import fits
from astropy.wcs import WCS
from astropy.coordinates import SkyCoord
import astropy.units as u
from astropy.visualization import (ZScaleInterval,
                                   ImageNormalize,
                                   AsinhStretch)
from astropy.stats import sigma_clipped_stats
from photutils.aperture import (CircularAperture,
                                CircularAnnulus,
                                aperture_photometry)
from photutils.detection import DAOStarFinder

logging.basicConfig(level=logging.ERROR)
warnings.filterwarnings('ignore')
logger = logging.getLogger('Fotometria')


# ─────────────────────────────────────────────────────────────
# Configuración
# ─────────────────────────────────────────────────────────────
@dataclass
class ConfigFotometria:
    FWHM_MINIMO:                  float = 1.0
    SNR_MINIMO:                   float = 5.0
    FACTOR_APERTURA_ESTRELLA:     float = 1.5
    FACTOR_ANILLO_INTERNO:        float = 2.5
    FACTOR_ANILLO_EXTERNO:        float = 4.0
    ANCHO_ANILLO_PIXELES:         float = 3.0
    FWHM_POR_DEFECTO:             float = 3.0
    UMBRAL_SUPERPOSICION_CRITICA: float = 0.2
    UMBRAL_SUPERPOSICION_PARCIAL: float = 0.05
    ZP_SIGMA_CLIP:                float = 2.5


# ─────────────────────────────────────────────────────────────
# Paletas matplotlib
# ─────────────────────────────────────────────────────────────
_DARK = {
    'bg': '#0a0e1a', 'axes_bg': '#0f1525',
    'grid': '#1e2a40', 'text': '#e8eaf6',
    'text_dim': '#78909c', 'accent': '#64b5f6',
    'accent2': '#81c784', 'accent3': '#ffb74d',
    'danger': '#ef5350', 'warning': '#ffa726',
    'ok': '#66bb6a', 'c_normal': '#00e5ff',
    'c_warn': '#ffab40', 'c_crit': '#ff5252',
}
_LIGHT = {
    'bg': '#fafbfc', 'axes_bg': '#ffffff',
    'grid': '#e0e6ef', 'text': '#1a2340',
    'text_dim': '#546e7a', 'accent': '#1565c0',
    'accent2': '#2e7d32', 'accent3': '#e65100',
    'danger': '#c62828', 'warning': '#ef6c00',
    'ok': '#2e7d32', 'c_normal': '#0277bd',
    'c_warn': '#e65100', 'c_crit': '#c62828',
}


def _setup_style(dark: bool) -> dict:
    p = _DARK if dark else _LIGHT
    plt.rcParams.update({
        'figure.facecolor': p['bg'],
        'axes.facecolor':   p['axes_bg'],
        'axes.edgecolor':   p['grid'],
        'axes.labelcolor':  p['text'],
        'axes.titlecolor':  p['text'],
        'xtick.color':      p['text_dim'],
        'ytick.color':      p['text_dim'],
        'grid.color':       p['grid'],
        'grid.alpha':       0.5,
        'grid.linewidth':   0.6,
        'text.color':       p['text'],
        'legend.facecolor': p['axes_bg'],
        'legend.edgecolor': p['grid'],
        'legend.labelcolor': p['text'],
        'font.family':      'DejaVu Sans',
        'font.size':        11,
        'axes.titlesize':   13,
        'axes.labelsize':   11,
    })
    return p


def _fig_to_b64(fig: plt.Figure, dpi: int = 130) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=dpi,
                bbox_inches='tight', pad_inches=0.15)
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


# ─────────────────────────────────────────────────────────────
# Utilidades de catálogo
# ─────────────────────────────────────────────────────────────
def detectar_tipo_catalogo(df: pd.DataFrame) -> str:
    """
    Detecta el tipo de catálogo a partir de las columnas del CORR.
    Retorna: 'Tycho-V' | 'Gaia-G' | 'desconocido'
    """
    cols = [c.strip().lower() for c in df.columns]
    if 'mag_vt' in cols or 'mag_bt' in cols:
        return 'Tycho-V'
    if ('phot_bp_mean_mag' in cols
            or 'phot_rp_mean_mag' in cols):
        return 'Gaia-G'
    if 'mag' in cols:
        return 'Gaia-G'   # corr tipo Gaia usa 'mag' como G
    return 'desconocido'


def calcular_mag_catalogo(df: pd.DataFrame,
                          tipo: str) -> pd.Series:
    """
    Calcula la magnitud de catálogo según el tipo detectado.

    Tycho-V:
        mag = MAG_VT  (magnitud V estándar)

    Gaia-G:
        mag = (phot_bp_mean_mag + phot_rp_mean_mag) / 2
        ← fórmula del tutor
        Si no tiene BP/RP usa columna 'mag' (Gaia G)
    """
    n = len(df)
    cols_lower = {c.strip().lower(): c for c in df.columns}

    mag = pd.Series(np.nan, index=df.index)

    if tipo == 'Tycho-V':
        col = cols_lower.get('mag_vt')
        if col:
            mag = pd.to_numeric(df[col], errors='coerce')
            # Fallback a MAG si MAG_VT es todo NaN
            if mag.isna().all():
                col2 = cols_lower.get('mag')
                if col2:
                    mag = pd.to_numeric(df[col2],
                                        errors='coerce')

    elif tipo == 'Gaia-G':
        col_bp = cols_lower.get('phot_bp_mean_mag')
        col_rp = cols_lower.get('phot_rp_mean_mag')
        if col_bp and col_rp:
            bp = pd.to_numeric(df[col_bp], errors='coerce')
            rp = pd.to_numeric(df[col_rp], errors='coerce')
            mag = (bp + rp) / 2.0
        else:
            # Fallback: columna 'mag' genérica de Gaia
            col_g = cols_lower.get('mag')
            if col_g:
                mag = pd.to_numeric(df[col_g],
                                    errors='coerce')

    return mag


# ─────────────────────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────────────────────
class FotometriaLogic:
    """
    Análisis fotométrico de apertura completo.
    v2: incluye mag_catalogo, catalogo_tipo, zp_individual.
    """

    def __init__(self, verbose: bool = False):
        self.df_resultados:  Optional[pd.DataFrame] = None
        self.wcs             = None
        self.imagen_data     = None
        self.header          = None
        self.radios: Dict    = {}
        self.superposiciones: Optional[pd.DataFrame] = None
        self.config          = ConfigFotometria()
        self.df_corr:  Optional[pd.DataFrame] = None
        self.catalogo_tipo:  str = 'desconocido'
        self.verbose         = verbose

        self.on_status_update:   Optional[Callable] = None
        self.on_progress_update: Optional[Callable] = None
        self.on_error:           Optional[Callable] = None

    # ── Callbacks ─────────────────────────────────────────────
    def set_callbacks(self, on_status_update=None,
                      on_progress_update=None,
                      on_error=None):
        self.on_status_update   = on_status_update
        self.on_progress_update = on_progress_update
        self.on_error           = on_error

    def _emit_status(self, msg: str):
        if self.verbose: print(f"[Foto] {msg}")
        if self.on_status_update:
            try: self.on_status_update(msg)
            except Exception: pass

    def _emit_progress(self, p: float, msg: str = ""):
        if self.on_progress_update:
            try: self.on_progress_update(p, msg)
            except Exception: pass

    def _emit_error(self, msg: str):
        if self.on_error:
            try: self.on_error(msg)
            except Exception: pass

    def _log(self, msg: str):
        if self.verbose: print(f"[Foto] {msg}")
        self._emit_status(msg)

    # ── Pipeline ──────────────────────────────────────────────
    def analisis_completo(self,
                          ruta_corr:   str,
                          ruta_imagen: str,
                          ruta_wcs:    Optional[str] = None
                          ) -> Optional[pd.DataFrame]:
        try:
            self._emit_progress(0.10, "Iniciando análisis...")
            self._cargar_datos(ruta_corr, ruta_imagen, ruta_wcs)

            self._emit_progress(0.25, "Detectando catálogo...")
            self.catalogo_tipo = detectar_tipo_catalogo(
                self.df_corr)
            self._log(f"Catálogo: {self.catalogo_tipo}")

            self._emit_progress(0.35, "Procesando coordenadas...")
            df_coords = self._procesar_coordenadas()

            self._emit_progress(0.50, "Calculando radios de apertura...")
            self.radios = self._calcular_radios()

            self._emit_progress(0.65, "Ejecutando fotometría...")
            self.df_resultados = self._ejecutar_fotometria(
                df_coords)

            self._emit_progress(0.80, "Enriqueciendo con catálogo...")
            self._enriquecer_con_catalogo()

            self._emit_progress(0.92, "Procesando superposiciones...")
            self._procesar_superposiciones()

            self._emit_progress(1.00, "Análisis completado")
            self._log(
                f"✅ {len(self.df_resultados)} estrellas | "
                f"catálogo: {self.catalogo_tipo}")
            return self.df_resultados

        except Exception as e:
            import traceback
            traceback.print_exc()
            msg = f"Error en análisis: {e}"
            logger.error(msg)
            self._emit_error(msg)
            return None

    # ── Carga ─────────────────────────────────────────────────
    def _cargar_datos(self, ruta_corr, ruta_imagen, ruta_wcs):
        for ruta, nombre in [(ruta_corr,   "CORR"),
                             (ruta_imagen, "imagen")]:
            if not os.path.exists(ruta):
                raise FileNotFoundError(
                    f"Archivo {nombre} no encontrado: {ruta}")

        # Detectar truncado/corrupto ANTES de acceder a .data para dar
        # un mensaje claro (astropy rompería con un ValueError críptico
        # de reshape si faltan bytes de datos).
        try:
            size_real = os.path.getsize(ruta_imagen)
            with fits.open(ruta_imagen, memmap=False) as h:
                fi = h.fileinfo(0) or {}
                dat_loc = fi.get('datLoc') or fi.get('data_offset')
                dat_span = fi.get('datSpan') or fi.get('dat_span')
                if dat_loc is not None and dat_span is not None:
                    size_esperado = dat_loc + dat_span
                    if size_real < size_esperado:
                        pct = 100.0 * size_real / size_esperado
                        raise ValueError(
                            f"La imagen FITS está truncada o corrupta "
                            f"({size_real:,} de {size_esperado:,} bytes, "
                            f"{pct:.1f}% disponible). Reintenta el paso "
                            f"de astrometría para descargarla de nuevo."
                        )
        except (ValueError, OSError):
            raise
        except Exception:
            pass  # no bloquear: fits.open de abajo dará el error real

        with fits.open(ruta_imagen, memmap=False) as h:
            data = h[0].data
            if data is None and len(h) > 1:
                data = h[1].data
            if data is None:
                raise ValueError("Sin datos de imagen")

            # ── Convertir a 2D ────────────────────────────────
            if data.ndim == 2:
                self.imagen_data = data.astype(np.float64)
            elif data.ndim == 3:
                if data.shape[0] == 3:
                    # RGB → luminancia ITU-R BT.601
                    self.imagen_data = (
                        0.299 * data[0].astype(np.float64) +
                        0.587 * data[1].astype(np.float64) +
                        0.114 * data[2].astype(np.float64))
                else:
                    self.imagen_data = data[0].astype(
                        np.float64)
            elif data.ndim == 4:
                self.imagen_data = data[0, 0].astype(
                    np.float64)
            else:
                raise ValueError(
                    f"Dimensiones no soportadas: {data.shape}")

            self.header = h[0].header
            try:
                w = WCS(self.header)
                self.wcs = w if w.is_celestial else None
            except Exception:
                self.wcs = None

        if self.wcs is None and ruta_wcs \
                and os.path.exists(ruta_wcs):
            try:
                with fits.open(ruta_wcs, memmap=False) as h:
                    self.wcs = WCS(h[0].header)
                self._log("WCS desde archivo externo")
            except Exception:
                pass

        self.df_corr = self._leer_corr(ruta_corr)

    def _leer_corr(self, ruta: str) -> pd.DataFrame:
        with fits.open(ruta, memmap=False) as h:
            if len(h) < 2:
                raise ValueError("CORR sin tabla")
            df = pd.DataFrame(h[1].data)

        # Normalizar nombres de columnas clave
        mapeo = {
            'field_x':  'field_x', 'x': 'field_x',
            'field_y':  'field_y', 'y': 'field_y',
            'field_ra': 'RA',      'ra': 'RA',
            'field_dec': 'DEC',    'dec': 'DEC',
            'field_id': 'id',
        }
        for old, new in mapeo.items():
            if old in df.columns and old != new:
                df = df.rename(columns={old: new})

        # Convertir columnas numéricas
        num_cols = ['RA', 'DEC', 'field_x', 'field_y',
                    'MAG', 'MAG_BT', 'MAG_VT', 'MAG_HP',
                    'mag', 'phot_bp_mean_mag',
                    'phot_rp_mean_mag', 'FLUX',
                    'BACKGROUND', 'match_weight']
        for col in num_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col],
                                        errors='coerce')

        df = df.dropna(subset=['field_x', 'field_y'])
        self._log(f"CORR: {len(df)} estrellas | "
                  f"cols: {list(df.columns)}")
        return df

    # ── Coordenadas ───────────────────────────────────────────
    def _procesar_coordenadas(self) -> pd.DataFrame:
        df = self.df_corr.copy()

        if (all(c in df.columns for c in ['RA', 'DEC'])
                and self.wcs and self.wcs.is_celestial):
            try:
                coords = SkyCoord(
                    ra=df['RA'] * u.degree,
                    dec=df['DEC'] * u.degree,
                    frame='icrs')
                x, y = self.wcs.world_to_pixel(coords)
                df['x_imagen'] = x
                df['y_imagen'] = y
                self._log("Coordenadas convertidas con WCS")
            except Exception:
                df['x_imagen'] = df['field_x']
                df['y_imagen'] = df['field_y']
        else:
            df['x_imagen'] = df['field_x']
            df['y_imagen'] = df['field_y']

        h, w = self.imagen_data.shape
        mask = (df['x_imagen'].between(0, w - 1) &
                df['y_imagen'].between(0, h - 1))
        return df[mask].copy()

    # ── Radios adaptativos ────────────────────────────────────
    def _calcular_radios(self) -> Dict:
        mean, median, std = sigma_clipped_stats(
            self.imagen_data, sigma=3.0)

        h, w = self.imagen_data.shape
        escala = max(h, w) / 1000.0
        fwhm_min_adapt = max(self.config.FWHM_MINIMO,
                             2.0 * escala)

        fwhm_avg       = None
        fwhm_calculado = False

        for fwhm_ini in [3.0, 5.0, 8.0]:
            for factor in [5.0, 3.0, 2.0]:
                try:
                    daofind = DAOStarFinder(
                        fwhm=fwhm_ini * escala,
                        threshold=factor * std,
                        sharplo=0.1, sharphi=1.5,
                        roundlo=-1.5, roundhi=1.5)
                    sources = daofind(
                        self.imagen_data - median)

                    if (sources is not None
                            and len(sources) >= 3):
                        est = self._calcular_fwhm(
                            sources, median, std, escala)
                        if (est
                                and est > fwhm_min_adapt):
                            fwhm_avg       = est
                            fwhm_calculado = True
                            self._log(
                                f"FWHM={fwhm_avg:.2f}px "
                                f"escala={escala:.1f}x")
                            break
                except Exception:
                    continue
            if fwhm_avg:
                break

        if not fwhm_avg:
            fwhm_avg = self.config.FWHM_POR_DEFECTO * escala
            self._log(
                f"FWHM defecto adaptativo: {fwhm_avg:.2f}px")

        fe = max(fwhm_min_adapt, fwhm_avg)
        c  = self.config
        return {
            'radio_estrella':     fe * c.FACTOR_APERTURA_ESTRELLA,
            'radio_fondo_interno': fe * c.FACTOR_ANILLO_INTERNO,
            'radio_fondo_externo': (
                fe * c.FACTOR_ANILLO_INTERNO
                + c.ANCHO_ANILLO_PIXELES * escala),
            'fwhm_estimado':  fwhm_avg,
            'fwhm_calculado': fwhm_calculado,
            'std_background':    std,
            'median_background': median,
            'escala_imagen':     escala,
        }

    def _calcular_fwhm(self, sources, median,
                       std, escala=1.0
                       ) -> Optional[float]:
        img    = self.imagen_data - median
        vals   = []
        margen = int(12 * escala)
        valid  = [
            s for s in sources
            if (margen <= s['xcentroid'] < img.shape[1]-margen
                and margen <= s['ycentroid'] < img.shape[0]-margen
                and s['peak'] / std >= self.config.SNR_MINIMO)
        ]
        for s in sorted(valid,
                        key=lambda x: x['peak'],
                        reverse=True)[:50]:
            v = self._fwhm_radial(
                img, s['xcentroid'],
                s['ycentroid'], s['peak'],
                escala=escala)
            if v:
                vals.append(v)

        if len(vals) >= 3:
            arr  = np.array(vals)
            m, s = arr.mean(), arr.std()
            thr  = 2.5 if len(arr) > 20 else 2.0
            filt = arr[np.abs(arr - m) < thr * s]
            if len(filt) >= 3:
                return float(np.median(filt))
        return None

    def _fwhm_radial(self, img, cx, cy,
                     peak, escala=1.0
                     ) -> Optional[float]:
        try:
            sz   = max(25, int(25 * escala))
            xi   = int(round(cx))
            yi   = int(round(cy))
            xmin = xi - sz // 2
            ymin = yi - sz // 2
            xmax = xmin + sz
            ymax = ymin + sz
            if (xmin < 0 or ymin < 0
                    or xmax >= img.shape[1]
                    or ymax >= img.shape[0]):
                return None

            reg = img[ymin:ymax, xmin:xmax]
            cxr = cx - xi + sz // 2
            cyr = cy - yi + sz // 2
            y, x = np.ogrid[:reg.shape[0], :reg.shape[1]]
            r    = np.sqrt((x-cxr)**2 + (y-cyr)**2)
            mr   = min(reg.shape) // 2 - 2
            paso = max(0.3, 0.3 * escala)
            radii, prof = [], []

            for rad in np.arange(0, mr, paso):
                dr   = paso / 2
                mask = (r >= rad-dr) & (r < rad+dr)
                if mask.sum() >= 3:
                    prof.append(float(np.median(reg[mask])))
                    radii.append(rad)

            if len(prof) < 5:
                return None

            prof  = gaussian_filter1d(np.array(prof), 0.5)
            half  = peak / 2
            above = np.where(prof >= half)[0]

            if len(above) >= 2:
                i0, i1 = above[0], above[-1]
                r0 = (radii[i0-1]
                      + (half - prof[i0-1])
                      / (prof[i0] - prof[i0-1])
                      * (radii[i0] - radii[i0-1])
                      if i0 > 0 else radii[i0])
                r1 = (radii[i1]
                      + (half - prof[i1])
                      / (prof[i1+1] - prof[i1])
                      * (radii[i1+1] - radii[i1])
                      if i1 < len(radii)-1
                      else radii[i1])
                fwhm = 2 * r1
                fmin = 0.5 * escala
                fmax = 30.0 * escala
                return fwhm if fmin < fwhm < fmax else None
        except Exception:
            pass
        return None

    # ── Fotometría ────────────────────────────────────────────
    def _ejecutar_fotometria(self,
                              df: pd.DataFrame
                              ) -> pd.DataFrame:
        if len(df) == 0:
            raise ValueError("Sin estrellas válidas")

        img  = np.array(self.imagen_data, dtype=np.float64)
        h, w = img.shape

        mask = (df['x_imagen'].between(0, w-1) &
                df['y_imagen'].between(0, h-1))
        df   = df[mask].copy()
        if len(df) == 0:
            raise ValueError("Sin coordenadas válidas")

        self._log(f"Procesando {len(df)} estrellas")
        n   = len(df)
        pos = list(zip(df['x_imagen'].astype(float),
                       df['y_imagen'].astype(float)))
        r   = self.radios

        aper = CircularAperture(pos, r=r['radio_estrella'])
        annu = CircularAnnulus(pos,
                               r_in=r['radio_fondo_interno'],
                               r_out=r['radio_fondo_externo'])
        err  = np.sqrt(
            np.maximum(img, 0)
            + r['std_background']**2).astype(np.float64)

        ph_a = aperture_photometry(img, aper, error=err)
        ph_n = aperture_photometry(img, annu, error=err)

        ae   = float(aper.area)
        an   = float(annu.area)
        fe   = np.array(ph_a['aperture_sum'], np.float64)
        fn   = np.array(ph_n['aperture_sum'], np.float64)
        ee   = np.array(ph_a['aperture_sum_err'], np.float64)

        with np.errstate(divide='ignore', invalid='ignore'):
            sky  = np.where(an > 0, fn / an, 0)
            flux = fe - sky * ae
            mag  = np.where(flux > 0,
                            -2.5*np.log10(flux), np.nan)
            emag = np.where(
                (flux > 0) & (ee > 0),
                2.5/np.log(10) * ee/flux, np.nan)
            snr  = np.where(ee > 0, flux/ee, np.nan)

        ids = (df['id'].values
               if 'id' in df.columns
               else np.arange(n))

        res = {
            'id':                  ids,
            'x_pixel':             df['x_imagen'].values.astype(np.float64),
            'y_pixel':             df['y_imagen'].values.astype(np.float64),
            'RA':                  df['RA'].values.astype(np.float64) if 'RA' in df.columns else np.full(n, np.nan),
            'DEC':                 df['DEC'].values.astype(np.float64) if 'DEC' in df.columns else np.full(n, np.nan),
            'flujo_neto':          flux,
            'mag_instrumental':    mag,
            'error_mag':           emag,
            'snr':                 snr,
            'radio_apertura':      np.full(n, r['radio_estrella']),
            'fwhm_estimado':       np.full(n, r['fwhm_estimado']),
            'fwhm_calculado':      np.full(n, r['fwhm_calculado']),
            'radio_fondo_interno': np.full(n, r['radio_fondo_interno']),
            'radio_fondo_externo': np.full(n, r['radio_fondo_externo']),
            'std_background':      np.full(n, r['std_background']),
            'median_background':   np.full(n, r['median_background']),
            # Catálogo — se llenan en _enriquecer_con_catalogo
            'mag_catalogo':        np.full(n, np.nan),
            'catalogo_tipo':       np.full(n, 'sin_catalogo', dtype=object),
            'zp_individual':       np.full(n, np.nan),
            # Superposiciones — se llenan después
            'tiene_superposicion': np.zeros(n, bool),
            'tipo_superposicion':  np.full(n, 'ninguna', object),
            'nivel_criticidad':    np.full(n, 'ninguno', object),
            'num_superposiciones': np.zeros(n, np.int32),
        }

        # Columnas extras del CORR según catálogo
        for col in ['MAG_BT', 'MAG_VT', 'MAG_HP',
                    'phot_bp_mean_mag', 'phot_rp_mean_mag',
                    'FLUX', 'BACKGROUND']:
            if col in df.columns:
                res[col] = df[col].values.astype(np.float64)

        result = pd.DataFrame(res)
        self._log(f"Fotometría: {len(result)} estrellas")
        return result

    # ── Enriquecer con catálogo ───────────────────────────────
    def _enriquecer_con_catalogo(self):
        """
        Agrega mag_catalogo, catalogo_tipo y zp_individual
        al df_resultados usando las columnas del CORR.
        """
        if self.df_resultados is None:
            return

        tipo = self.catalogo_tipo

        # Calcular mag_catalogo desde df_corr alineado
        # por índice (el orden se preserva del _leer_corr)
        mag_cat = calcular_mag_catalogo(
            self.df_corr, tipo)

        # Alinear por posición (df_resultados puede ser
        # subconjunto del df_corr tras filtro de coordenadas)
        # Usamos 'id' del CORR como clave de alineación
        if 'id' in self.df_corr.columns:
            id_to_mag = dict(zip(
                self.df_corr.get('id',
                                 self.df_corr.index),
                mag_cat.values))
        else:
            id_to_mag = dict(zip(
                self.df_corr.index, mag_cat.values))

        for idx, row in self.df_resultados.iterrows():
            eid = row['id']
            mc  = id_to_mag.get(eid, np.nan)

            self.df_resultados.at[idx, 'mag_catalogo'] = mc
            self.df_resultados.at[idx, 'catalogo_tipo'] = (
                tipo if pd.notna(mc) else 'sin_catalogo')

            # ZP individual = mag_catalogo - mag_instrumental
            mi = row['mag_instrumental']
            if pd.notna(mc) and pd.notna(mi):
                self.df_resultados.at[
                    idx, 'zp_individual'] = mc - mi
            else:
                self.df_resultados.at[
                    idx, 'zp_individual'] = np.nan

        n_con_cat = self.df_resultados[
            'mag_catalogo'].notna().sum()
        self._log(
            f"Catálogo {tipo}: {n_con_cat}/"
            f"{len(self.df_resultados)} estrellas con mag")

    # ── Superposiciones ───────────────────────────────────────
    def _procesar_superposiciones(self):
        self.superposiciones = self._detectar_superposiciones()
        self._actualizar_info_superposiciones()

    def _detectar_superposiciones(self) -> pd.DataFrame:
        if len(self.df_resultados) < 2:
            return pd.DataFrame()

        rows  = []
        coords = self.df_resultados[
            ['x_pixel', 'y_pixel']].values
        ids   = self.df_resultados['id'].values
        n     = len(self.df_resultados)
        re    = self.radios['radio_estrella']
        rfo   = self.radios['radio_fondo_externo']
        rfi   = self.radios['radio_fondo_interno']
        c     = self.config

        for i in range(n):
            for j in range(i+1, n):
                d = float(np.sqrt(
                    np.sum((coords[i]-coords[j])**2)))
                if d < 2*re:
                    a   = self._area_inter(d, re, re)
                    pct = a/(np.pi*re**2)*100
                    tipo = ('critica_apertura'
                            if pct > c.UMBRAL_SUPERPOSICION_CRITICA*100
                            else 'parcial_apertura')
                    crit = ('alto'
                            if pct > c.UMBRAL_SUPERPOSICION_CRITICA*100
                            else 'medio')
                    rows.append({
                        'id1': ids[i], 'id2': ids[j],
                        'distancia': d, 'tipo': tipo,
                        'porcentaje_superposicion': pct,
                        'nivel_criticidad': crit})
                elif d < 2*rfo:
                    a   = self._area_inter(d, rfo, rfo)
                    an  = np.pi*(rfo**2-rfi**2)
                    pct = a/an*100
                    if pct > c.UMBRAL_SUPERPOSICION_PARCIAL*100:
                        rows.append({
                            'id1': ids[i], 'id2': ids[j],
                            'distancia': d, 'tipo': 'fondo',
                            'porcentaje_superposicion': pct,
                            'nivel_criticidad': 'bajo'})

        df = pd.DataFrame(rows)
        if len(df) > 0:
            self._log(f"Superposiciones: {len(df)}")
        return df

    def _area_inter(self, d, r1, r2) -> float:
        if d >= r1+r2: return 0.0
        if d <= abs(r1-r2): return np.pi*min(r1,r2)**2
        A = r1**2*np.arccos((d**2+r1**2-r2**2)/(2*d*r1))
        B = r2**2*np.arccos((d**2+r2**2-r1**2)/(2*d*r2))
        C = 0.5*np.sqrt((-d+r1+r2)*(d+r1-r2)
                        *(d-r1+r2)*(d+r1+r2))
        return A+B-C

    def _actualizar_info_superposiciones(self):
        if (self.superposiciones is None
                or len(self.superposiciones) == 0):
            return
        info  = {}
        order = {'alto': 3, 'medio': 2,
                 'bajo': 1, 'ninguno': 0}
        for _, row in self.superposiciones.iterrows():
            for eid in [row['id1'], row['id2']]:
                if eid not in info:
                    info[eid] = {'count': 0, 'tipos': [],
                                 'crit': 'ninguno'}
                d = info[eid]
                d['count'] += 1
                d['tipos'].append(row['tipo'])
                nc = row['nivel_criticidad']
                if order.get(nc,0) > order.get(d['crit'],0):
                    d['crit'] = nc

        for idx, row in self.df_resultados.iterrows():
            eid = row['id']
            if eid in info:
                d = info[eid]
                self.df_resultados.at[
                    idx, 'tiene_superposicion'] = True
                self.df_resultados.at[
                    idx, 'num_superposiciones'] = d['count']
                self.df_resultados.at[
                    idx, 'nivel_criticidad'] = d['crit']
                self.df_resultados.at[
                    idx, 'tipo_superposicion'] = max(
                    set(d['tipos']),
                    key=d['tipos'].count)

    def _limpiar_info_superposiciones(self):
        if self.df_resultados is None:
            return
        filas = []
        for _, row in self.df_resultados.iterrows():
            d = row.to_dict()
            d.update({
                'tiene_superposicion': False,
                'tipo_superposicion':  'ninguna',
                'nivel_criticidad':    'ninguno',
                'num_superposiciones': 0})
            filas.append(d)
        if filas:
            self.df_resultados = pd.DataFrame(filas)

    def recalcular_superposiciones_tras_eliminacion(self):
        try:
            if (self.df_resultados is None
                    or len(self.df_resultados) < 2):
                self.superposiciones = pd.DataFrame(
                    columns=['id1', 'id2', 'distancia',
                             'tipo',
                             'porcentaje_superposicion',
                             'nivel_criticidad'])
                self._limpiar_info_superposiciones()
                return
            self._limpiar_info_superposiciones()
            self.superposiciones = (
                self._detectar_superposiciones())
            self._actualizar_info_superposiciones()
        except Exception as e:
            logger.error(f"Error recalculando: {e}")
            self.superposiciones = pd.DataFrame()

    # ── Color por superposición ───────────────────────────────
    def _color_estrella(self, eid) -> str:
        if (self.superposiciones is None
                or len(self.superposiciones) == 0):
            return 'ok'
        mask = ((self.superposiciones['id1'] == eid) |
                (self.superposiciones['id2'] == eid))
        if not mask.any():
            return 'ok'
        crit = self.superposiciones[
            mask]['nivel_criticidad'].values
        if 'alto'  in crit: return 'danger'
        if 'medio' in crit: return 'warning'
        return 'ok'

    # ─────────────────────────────────────────────────────────
    # GRÁFICA 1 — Aperturas (oscuro)
    # ─────────────────────────────────────────────────────────
    def generar_grafico_aperturas(self,
                                   mostrar_grafico=False,
                                   output_path=None,
                                   max_estrellas=60
                                   ) -> Optional[str]:
        if (self.df_resultados is None
                or self.imagen_data is None):
            raise ValueError("Sin datos")

        p   = _setup_style(dark=True)
        fig = plt.figure(figsize=(8, 6),
                         facecolor=p['bg'])
        ax  = fig.add_subplot(111)
        ax.set_facecolor(p['axes_bg'])

        norm = ImageNormalize(
            self.imagen_data,
            interval=ZScaleInterval(),
            stretch=AsinhStretch(a=0.1))
        ax.imshow(self.imagen_data, cmap='inferno',
                  norm=norm, origin='lower',
                  alpha=0.9, interpolation='lanczos')

        df  = self.df_resultados.head(max_estrellas)
        r   = self.radios
        col_map = {'ok':      p['c_normal'],
                   'warning': p['c_warn'],
                   'danger':  p['c_crit']}

        for _, row in df.iterrows():
            ck  = self._color_estrella(row['id'])
            col = col_map[ck]

            ax.add_patch(Circle(
                (row['x_pixel'], row['y_pixel']),
                radius=r['radio_estrella'],
                fill=False, edgecolor=col,
                linewidth=1.6, alpha=0.9, zorder=5))
            for rr, ls in [
                (r['radio_fondo_interno'], '--'),
                (r['radio_fondo_externo'], '--'),
            ]:
                ax.add_patch(Circle(
                    (row['x_pixel'], row['y_pixel']),
                    radius=rr, fill=False,
                    edgecolor=col, linewidth=0.9,
                    linestyle=ls, alpha=0.5, zorder=4))

            # Etiqueta con ID y mag_catalogo si existe
            mc  = row.get('mag_catalogo', np.nan)
            lbl = (f"{row['id']}\n{mc:.2f}"
                   if pd.notna(mc) else str(row['id']))
            import matplotlib.patheffects as pe
            txt = ax.text(
                row['x_pixel'] + r['radio_fondo_externo'] + 4,
                row['y_pixel'], lbl,
                fontsize=7, color='white',
                va='center', zorder=6)
            txt.set_path_effects([
                pe.withStroke(linewidth=2,
                              foreground='black')])

        n_sup = (len(self.superposiciones)
                 if self.superposiciones is not None else 0)
        ax.set_title(
            f'Aperturas Fotométricas  —  '
            f'{len(df)}/{len(self.df_resultados)} estrellas'
            f'  |  {n_sup} superposiciones'
            f'  |  Catálogo: {self.catalogo_tipo}',
            color=p['text'], fontsize=12,
            fontweight='bold', pad=14)
        ax.set_xlabel('X (píxeles)', color=p['text'])
        ax.set_ylabel('Y (píxeles)', color=p['text'])
        ax.tick_params(colors=p['text_dim'])

        handles = [
            Line2D([0], [0], color=p['c_normal'],
                   lw=2, label='Normal'),
            Line2D([0], [0], color=p['c_warn'],
                   lw=2, label='Sup. parcial'),
            Line2D([0], [0], color=p['c_crit'],
                   lw=2, label='Sup. crítica'),
            Line2D([0], [0], color=p['c_normal'],
                   lw=1.2, ls='--', label='Anillo fondo'),
        ]
        ax.legend(handles=handles, loc='upper right',
                  fontsize=9, framealpha=0.85)
        fig.tight_layout()

        if output_path:
            os.makedirs(
                os.path.dirname(output_path)
                if os.path.dirname(output_path) else '.',
                exist_ok=True)
            fig.savefig(output_path, dpi=130,
                        bbox_inches='tight',
                        facecolor=p['bg'])
            self._log(f"Gráfico → {output_path}")

        b64 = _fig_to_b64(fig, dpi=100)
        if mostrar_grafico:
            plt.show()
        return b64

    # ─────────────────────────────────────────────────────────
    # GRÁFICA 2 — Histograma magnitudes (claro)
    # ─────────────────────────────────────────────────────────
    def generar_histograma_magnitudes(self,
                                       output_path=None
                                       ) -> Optional[str]:
        if not self.tiene_datos():
            return None

        p   = _setup_style(dark=False)
        fig, axes = plt.subplots(
            1, 2, figsize=(14, 6), facecolor=p['bg'])
        fig.suptitle(
            f'Distribución de Magnitudes '
            f'— Catálogo: {self.catalogo_tipo}',
            fontsize=14, fontweight='bold',
            color=p['text'], y=1.01)

        df  = self.df_resultados
        mag = df['mag_instrumental'].dropna()

        # Panel izq — histograma mag instrumental
        ax = axes[0]
        ax.set_facecolor(p['axes_bg'])
        if len(mag) > 0:
            n_h, bins, patches = ax.hist(
                mag, bins=25, edgecolor='white',
                linewidth=0.5)
            norm_h = Normalize(n_h.min(), n_h.max())
            for cnt, ptch in zip(n_h, patches):
                ptch.set_facecolor(
                    plt.cm.Blues(norm_h(cnt)))
            ax.axvline(mag.mean(), color=p['danger'],
                       lw=2, ls='--',
                       label=f'Media: {mag.mean():.2f}')
            ax.axvline(mag.median(), color=p['warning'],
                       lw=2, ls=':',
                       label=f'Mediana: {mag.median():.2f}')
            ax.legend(fontsize=9)

        ax.set_xlabel('Magnitud instrumental',
                      color=p['text'])
        ax.set_ylabel('N estrellas', color=p['text'])
        ax.set_title('Magnitud Instrumental',
                     color=p['text'])
        ax.grid(True, alpha=0.4)

        # Panel der — mag inst vs catálogo (ZP)
        ax2 = axes[1]
        ax2.set_facecolor(p['axes_bg'])

        sub = df[['mag_instrumental', 'mag_catalogo',
                  'zp_individual', 'snr']].dropna(
            subset=['mag_catalogo'])

        if len(sub) > 2:
            sc = ax2.scatter(
                sub['mag_catalogo'],
                sub['mag_instrumental'],
                c=sub['snr'], cmap='RdYlGn',
                s=60, alpha=0.85,
                edgecolors='white', linewidths=0.4,
                zorder=3)
            plt.colorbar(sc, ax=ax2, label='SNR')

            # Línea 1:1 (perfecta calibración)
            mn = min(sub['mag_catalogo'].min(),
                     sub['mag_instrumental'].min()) - 0.5
            mx = max(sub['mag_catalogo'].max(),
                     sub['mag_instrumental'].max()) + 0.5
            ax2.plot([mn, mx], [mn, mx],
                     color=p['danger'], lw=1.5,
                     ls=':', alpha=0.6, label='1:1')

            # ZP medio
            zp_med = sub['zp_individual'].median()
            ax2.plot([mn, mx],
                     [mn + zp_med, mx + zp_med],
                     color=p['accent'], lw=2, ls='--',
                     label=f'ZP≈{zp_med:.2f}')

            ax2.legend(fontsize=9)
            ax2.set_xlabel(
                f'Magnitud catálogo ({self.catalogo_tipo})',
                color=p['text'])
            ax2.set_ylabel('Magnitud instrumental',
                           color=p['text'])
            ax2.set_title('Instrumental vs Catálogo',
                          color=p['text'])
        else:
            snr = df['snr'].dropna()
            if len(snr) > 0:
                ax2.hist(snr, bins=20,
                         color=p['accent2'],
                         edgecolor='white', linewidth=0.5)
                ax2.axvline(snr.mean(),
                            color=p['danger'], lw=2,
                            ls='--',
                            label=f'Media: {snr.mean():.1f}')
                ax2.legend(fontsize=9)
            ax2.set_xlabel('SNR', color=p['text'])
            ax2.set_ylabel('N estrellas', color=p['text'])
            ax2.set_title('Distribución de SNR',
                          color=p['text'])

        ax2.grid(True, alpha=0.4)
        fig.tight_layout()

        if output_path:
            fig.savefig(output_path, dpi=130,
                        bbox_inches='tight',
                        facecolor=p['bg'])
        return _fig_to_b64(fig)

    # ─────────────────────────────────────────────────────────
    # GRÁFICA 3 — Diagrama HR / Mag vs posición (claro)
    # ─────────────────────────────────────────────────────────
    def generar_diagrama_hr(self,
                             output_path=None
                             ) -> Optional[str]:
        if not self.tiene_datos():
            return None

        p   = _setup_style(dark=False)
        fig = plt.figure(figsize=(14, 7),
                         facecolor=p['bg'])
        gs  = gridspec.GridSpec(1, 2, figure=fig,
                                wspace=0.35)
        df  = self.df_resultados

        # Panel izq — mag vs posición X
        ax1 = fig.add_subplot(gs[0])
        ax1.set_facecolor(p['axes_bg'])
        sub = df[['mag_instrumental', 'snr',
                  'x_pixel']].dropna(
            subset=['mag_instrumental', 'snr'])

        if len(sub) > 0:
            sc1 = ax1.scatter(
                sub['x_pixel'], sub['mag_instrumental'],
                c=sub['snr'], cmap='plasma',
                s=np.clip(sub['snr']*2, 10, 120),
                alpha=0.75, edgecolors='white',
                linewidths=0.3)
            cb1 = plt.colorbar(sc1, ax=ax1)
            cb1.set_label('SNR', color=p['text'])
            top5 = df.nsmallest(5, 'mag_instrumental')
            for _, row in top5.iterrows():
                if pd.notna(row['mag_instrumental']):
                    ax1.annotate(
                        f"#{row['id']}",
                        (row['x_pixel'],
                         row['mag_instrumental']),
                        xytext=(8, 0),
                        textcoords='offset points',
                        fontsize=8, color=p['accent3'])

        ax1.set_xlabel('Posición X (px)', color=p['text'])
        ax1.set_ylabel('Magnitud instrumental',
                       color=p['text'])
        ax1.set_title('Magnitud vs Posición X',
                      color=p['text'])
        ax1.invert_yaxis()
        ax1.grid(True, alpha=0.4)

        # Panel der — ZP individual por estrella
        ax2 = fig.add_subplot(gs[1])
        ax2.set_facecolor(p['axes_bg'])

        sub2 = df[['id', 'zp_individual',
                   'mag_catalogo', 'snr']].dropna(
            subset=['zp_individual'])

        if len(sub2) > 0:
            zp_med = sub2['zp_individual'].median()
            zp_std = sub2['zp_individual'].std()

            sc2 = ax2.scatter(
                sub2['mag_catalogo'],
                sub2['zp_individual'],
                c=sub2['snr'], cmap='viridis',
                s=60, alpha=0.85,
                edgecolors='white', linewidths=0.4)
            plt.colorbar(sc2, ax=ax2, label='SNR')

            ax2.axhline(zp_med, color=p['danger'],
                        lw=2, ls='--',
                        label=f'ZP mediana: {zp_med:.3f}')
            ax2.axhspan(zp_med - zp_std,
                        zp_med + zp_std,
                        alpha=0.15, color=p['danger'],
                        label=f'±σ={zp_std:.3f}')
            ax2.legend(fontsize=9)
            ax2.set_xlabel(
                f'Magnitud catálogo ({self.catalogo_tipo})',
                color=p['text'])
            ax2.set_ylabel('ZP individual',
                           color=p['text'])
            ax2.set_title('Zero Point por estrella',
                          color=p['text'])
        else:
            ax2.text(0.5, 0.5,
                     'Sin magnitudes de catálogo\n'
                     'para calcular ZP',
                     transform=ax2.transAxes,
                     ha='center', va='center',
                     color=p['text_dim'], fontsize=12)

        ax2.grid(True, alpha=0.4)
        fig.suptitle(
            f'Análisis Fotométrico — {self.catalogo_tipo}',
            fontsize=14, fontweight='bold',
            color=p['text'], y=1.01)
        fig.tight_layout()

        if output_path:
            fig.savefig(output_path, dpi=130,
                        bbox_inches='tight',
                        facecolor=p['bg'])
        return _fig_to_b64(fig)

    # ─────────────────────────────────────────────────────────
    # GRÁFICA 4 — Dashboard 2x2
    # ─────────────────────────────────────────────────────────
    def generar_dashboard(self,
                           output_path=None
                           ) -> Optional[str]:
        if not self.tiene_datos():
            return None

        pd_  = _setup_style(dark=True)
        fig  = plt.figure(figsize=(18, 14),
                          facecolor=pd_['bg'])
        gs   = gridspec.GridSpec(2, 2, figure=fig,
                                 hspace=0.38, wspace=0.32)
        df   = self.df_resultados
        r    = self.radios

        # ── [0,0] Imagen con aperturas ────────────────────
        ax00 = fig.add_subplot(gs[0, 0])
        ax00.set_facecolor(pd_['axes_bg'])
        norm = ImageNormalize(
            self.imagen_data,
            interval=ZScaleInterval(),
            stretch=AsinhStretch(a=0.1))
        ax00.imshow(self.imagen_data, cmap='inferno',
                    norm=norm, origin='lower', alpha=0.9,
                    interpolation='lanczos')
        col_map = {'ok':      pd_['c_normal'],
                   'warning': pd_['c_warn'],
                   'danger':  pd_['c_crit']}
        for _, row in df.head(50).iterrows():
            ck = self._color_estrella(row['id'])
            ax00.add_patch(Circle(
                (row['x_pixel'], row['y_pixel']),
                radius=r['radio_estrella'],
                fill=False, edgecolor=col_map[ck],
                linewidth=1.4, alpha=0.85))
        ax00.set_title('Imagen + Aperturas',
                       color=pd_['text'], fontsize=12)
        ax00.set_xlabel('X (px)',
                        color=pd_['text_dim'])
        ax00.set_ylabel('Y (px)',
                        color=pd_['text_dim'])
        ax00.tick_params(colors=pd_['text_dim'],
                         labelsize=8)

        # ── [0,1] Histograma magnitudes ───────────────────
        ax01 = fig.add_subplot(gs[0, 1])
        ax01.set_facecolor('#ffffff')
        mag = df['mag_instrumental'].dropna()
        if len(mag) > 0:
            n_h, bins, patches = ax01.hist(
                mag, bins=20, edgecolor='white',
                linewidth=0.5)
            norm_h = Normalize(n_h.min(), n_h.max())
            for cnt, ptch in zip(n_h, patches):
                ptch.set_facecolor(
                    plt.cm.Blues(norm_h(cnt)))
            ax01.axvline(mag.mean(), color='#c62828',
                         lw=1.8, ls='--',
                         label=f'μ={mag.mean():.2f}')
            ax01.axvline(mag.median(), color='#e65100',
                         lw=1.8, ls=':',
                         label=f'Med={mag.median():.2f}')
            ax01.legend(fontsize=8)
        ax01.set_xlabel('Magnitud instrumental',
                        color='#1a2340', fontsize=10)
        ax01.set_ylabel('N estrellas',
                        color='#1a2340', fontsize=10)
        ax01.set_title('Histograma Magnitudes',
                       color='#1a2340', fontsize=12)
        ax01.grid(True, alpha=0.35, color='#e0e6ef')
        ax01.set_facecolor('#fafbfc')

        # ── [1,0] ZP individual ───────────────────────────
        ax10 = fig.add_subplot(gs[1, 0])
        ax10.set_facecolor('#ffffff')
        sub_zp = df[['mag_catalogo',
                     'zp_individual', 'snr']].dropna(
            subset=['zp_individual'])

        if len(sub_zp) > 0:
            zp_med = sub_zp['zp_individual'].median()
            zp_std = sub_zp['zp_individual'].std()
            ax10.scatter(
                sub_zp['mag_catalogo'],
                sub_zp['zp_individual'],
                c=sub_zp['snr'], cmap='viridis',
                s=50, alpha=0.8,
                edgecolors='white', linewidths=0.3)
            ax10.axhline(
                zp_med, color='#c62828', lw=2,
                ls='--',
                label=f'ZP={zp_med:.3f}±{zp_std:.3f}')
            ax10.axhspan(zp_med-zp_std, zp_med+zp_std,
                         alpha=0.12, color='#c62828')
            ax10.legend(fontsize=8)
        ax10.set_xlabel(
            f'Mag. catálogo ({self.catalogo_tipo})',
            color='#1a2340', fontsize=10)
        ax10.set_ylabel('ZP individual',
                        color='#1a2340', fontsize=10)
        ax10.set_title('Zero Point por estrella',
                       color='#1a2340', fontsize=12)
        ax10.grid(True, alpha=0.35, color='#e0e6ef')
        ax10.set_facecolor('#fafbfc')

        # ── [1,1] Mapa superposiciones ────────────────────
        ax11 = fig.add_subplot(gs[1, 1])
        ax11.set_facecolor(pd_['axes_bg'])
        crit_col = {
            'ninguno': pd_['c_normal'],
            'bajo':    '#b2dfdb',
            'medio':   pd_['c_warn'],
            'alto':    pd_['c_crit'],
        }
        for _, row in df.iterrows():
            nc  = str(row.get('nivel_criticidad', 'ninguno'))
            col = crit_col.get(nc, pd_['c_normal'])
            sz  = 80 if nc == 'alto' else 35
            ax11.scatter(
                row['x_pixel'], row['y_pixel'],
                c=col, s=sz, alpha=0.85,
                edgecolors='white',
                linewidths=0.4, zorder=3)
        leg_s = [
            plt.Line2D([0], [0], marker='o', color='w',
                       markerfacecolor=crit_col[k],
                       markersize=8, label=k.capitalize())
            for k in ['ninguno', 'bajo', 'medio', 'alto']
        ]
        ax11.legend(handles=leg_s, fontsize=8,
                    loc='upper right')
        ax11.set_title('Mapa Superposiciones',
                       color=pd_['text'], fontsize=12)
        ax11.set_xlabel('X (px)',
                        color=pd_['text_dim'])
        ax11.set_ylabel('Y (px)',
                        color=pd_['text_dim'])
        ax11.tick_params(colors=pd_['text_dim'],
                         labelsize=8)
        ax11.invert_yaxis()

        n_sup = (len(self.superposiciones)
                 if self.superposiciones is not None else 0)
        fig.suptitle(
            f'Dashboard Fotométrico  —  '
            f'{len(df)} estrellas  |  '
            f'{n_sup} superposiciones  |  '
            f'Catálogo: {self.catalogo_tipo}',
            fontsize=15, fontweight='bold',
            color=pd_['text'], y=1.01)

        if output_path:
            os.makedirs(
                os.path.dirname(output_path)
                if os.path.dirname(output_path) else '.',
                exist_ok=True)
            fig.savefig(output_path, dpi=130,
                        bbox_inches='tight',
                        facecolor=pd_['bg'])
            self._log(f"Dashboard → {output_path}")
        return _fig_to_b64(fig)

    # ── Utilidades ────────────────────────────────────────────
    def tiene_datos(self) -> bool:
        return (self.df_resultados is not None
                and len(self.df_resultados) > 0)

    def guardar_resultados(self, output_path: str) -> bool:
        """
        Guarda el CSV con todas las columnas incluyendo
        mag_catalogo, catalogo_tipo y zp_individual.
        """
        try:
            if self.df_resultados is None:
                return False

            # Orden de columnas para el investigador
            COLS_ORDEN = [
                # Identificación
                'id', 'RA', 'DEC',
                'x_pixel', 'y_pixel',
                # Fotometría
                'flujo_neto',
                'mag_instrumental', 'error_mag', 'snr',
                # Catálogo y calibración
                'mag_catalogo', 'catalogo_tipo',
                'zp_individual',
                # Calidad de imagen
                'fwhm_estimado', 'fwhm_calculado',
                'radio_apertura',
                'radio_fondo_interno',
                'radio_fondo_externo',
                'std_background', 'median_background',
                # Superposiciones
                'tiene_superposicion',
                'tipo_superposicion',
                'nivel_criticidad',
                'num_superposiciones',
                # Datos originales catálogo
                # (si existen según tipo)
                'MAG_BT', 'MAG_VT', 'MAG_HP',
                'phot_bp_mean_mag', 'phot_rp_mean_mag',
            ]

            df = self.df_resultados.copy()
            cols = [c for c in COLS_ORDEN
                    if c in df.columns]
            # Agregar cualquier columna extra no listada
            extra = [c for c in df.columns
                     if c not in cols]
            cols_final = cols + extra

            df[cols_final].to_csv(output_path, index=False)
            self._log(f"CSV → {output_path} "
                      f"({len(df)} estrellas, "
                      f"{len(cols_final)} columnas)")
            return True
        except Exception as e:
            self._log(f"Error guardando: {e}")
            return False

    def obtener_resumen_fotometrico(self) -> Dict:
        if self.df_resultados is None:
            return {}
        df  = self.df_resultados
        res = {
            'estrellas_procesadas': len(df),
            'flujos_positivos': int(
                (df['flujo_neto'] > 0).sum()),
            'con_magnitud_catalogo': int(
                df['mag_catalogo'].notna().sum()),
            'catalogo_tipo': self.catalogo_tipo,
            'estadisticas': {},
        }

        for col, nombre in [
                ('mag_instrumental', 'mag_instrumental'),
                ('snr', 'snr'),
                ('zp_individual', 'zp_individual')]:
            vals = df[col].dropna() if col in df.columns \
                else pd.Series(dtype=float)
            if len(vals) > 0:
                res['estadisticas'][nombre] = {
                    'promedio':   float(vals.mean()),
                    'desviacion': float(vals.std()),
                    'min':        float(vals.min()),
                    'max':        float(vals.max()),
                }

        if self.radios:
            res['parametros_apertura'] = {
                k: self.radios[k]
                for k in ['fwhm_estimado',
                          'fwhm_calculado',
                          'radio_estrella',
                          'radio_fondo_interno',
                          'radio_fondo_externo']
                if k in self.radios
            }
        return res

    def obtener_resumen_superposiciones(self) -> Dict:
        if (self.superposiciones is None
                or len(self.superposiciones) == 0):
            return {'total': 0, 'por_tipo': {},
                    'por_criticidad': {}}
        return {
            'total': len(self.superposiciones),
            'por_tipo': self.superposiciones[
                'tipo'].value_counts().to_dict(),
            'por_criticidad': self.superposiciones[
                'nivel_criticidad'].value_counts().to_dict(),
        }
