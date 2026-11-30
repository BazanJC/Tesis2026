"""Controlador del paso de validación de frames (flujo de fotometría).

Puente entre la vista ValidacionEstrellasView y el reporte del clasificador
(`resultados_fits/resultados_fits_*.csv`), el mismo fuente que
TrackingService.frame_categories lee para decidir el tratamiento de cada
frame. Corregir una categoría aquí cambia el comportamiento del tracking.
"""

from __future__ import annotations

import glob
import os
import shutil

import pandas as pd

from core.state import AppState
from services.field_plot import render_field_graph_b64
from services.tracking_service import TrackingService


class ValidacionEstrellasController:

    def __init__(self):
        self._field = None          # SeleccionEstrellasController cacheado
        self._field_error = ""
        self._plot_cache = None     # PNG base64 de la última gráfica
        self._plot_cache_key = None

    # ── Datos ──────────────────────────────────────────────────
    def get_frames(self) -> list[str]:
        """Frames candidatos (el de referencia primero)."""
        return TrackingService.list_frames(
            AppState.shared_text or "",
            AppState.reference_image_path or "",
        )

    def get_frame_categories(self, frames: list[str]) -> dict[str, str]:
        """{ruta_normalizada: categoria} según el CSV más reciente."""
        return TrackingService.frame_categories(
            AppState.shared_text or "", frames
        )

    def is_field_validated(self) -> bool:
        return bool(AppState.field_validated)

    # ── Grafo de nodos del campo ───────────────────────────────
    K_VECINOS = 3

    def get_field_graph_b64(self) -> str | None:
        """PNG base64 del grafo de nodos del catálogo.

        Cada estrella es un nodo en sus coordenadas de píxel unido a
        sus K vecinas más cercanas. Usa el catálogo del paso de
        selección (`resultados_fotometria.csv`) y marca las
        referencias/estrella de estudio elegidas allí.
        """
        self._field_error = ""
        if self._field is None:
            try:
                from controllers.seleccion_estrellas_controller import (
                    SeleccionEstrellasController,
                )

                ctrl = SeleccionEstrellasController()
                ok, msg = ctrl.cargar_datos()
                if not ok:
                    self._field_error = msg
                    return None
                self._field = ctrl
            except Exception as exc:
                self._field_error = str(exc)
                return None

        df = self._field.get_df()
        if df is None:
            self._field_error = "Sin catálogo del campo"
            return None

        refs = set(AppState.selected_reference_ids or [])
        estudio = AppState.selected_study_id
        key = (frozenset(refs), estudio)
        if self._plot_cache is not None and self._plot_cache_key == key:
            return self._plot_cache

        b64 = render_field_graph_b64(
            df, refs, estudio, k=self.K_VECINOS
        )
        if b64:
            self._plot_cache = b64
            self._plot_cache_key = key
        return b64

    def get_field_error(self) -> str:
        return self._field_error

    # ── Reporte del clasificador ───────────────────────────────
    def get_report_path(self) -> str:
        """CSV de resultados más reciente (mismo criterio del tracking)."""
        carpeta = AppState.shared_text or ""
        result_dir = os.path.join(carpeta, "resultados_fits")
        reports = glob.glob(os.path.join(result_dir, "resultados_fits_*.csv"))
        if not reports:
            return ""
        return max(reports, key=os.path.getmtime)

    def cargar_reporte(self) -> pd.DataFrame | None:
        path = self.get_report_path()
        if not path or not os.path.isfile(path):
            return None
        try:
            return pd.read_csv(path)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError):
            return None

    # ── Corrección de categorías ───────────────────────────────
    def guardar_categoria(
        self, frame_path: str, nueva_categoria: str
    ) -> tuple[bool, str]:
        """Escribe la categoría corregida en el CSV del clasificador.

        Empareja por ruta absoluta; si no hay match exacto cae al nombre
        base (mismo criterio que TrackingService.frame_categories).
        """
        path = self.get_report_path()
        if not path:
            return (False, "No hay CSV de resultados de clasificación")
        nueva = str(nueva_categoria or "").strip().casefold()
        if not nueva:
            return (False, "Categoría vacía")

        try:
            report = pd.read_csv(path)
            if not {"archivo", "categoria"}.issubset(report.columns):
                return (False, "El CSV no tiene las columnas archivo/categoria")

            carpeta = AppState.shared_text or ""
            objetivo = os.path.normcase(os.path.abspath(frame_path))
            refer = os.path.basename(frame_path).casefold()

            def _norm(value) -> str | None:
                if pd.isna(value):
                    return None
                reported = str(value).strip()
                if not os.path.isabs(reported):
                    reported = os.path.join(carpeta, reported)
                return os.path.normcase(os.path.abspath(reported))

            mask = report["archivo"].map(
                lambda v: _norm(v) == objetivo
            )
            if not mask.any():
                # Fallback por nombre base
                mask = report["archivo"].map(
                    lambda v: None
                    if pd.isna(v)
                    else os.path.basename(str(v)).strip().casefold()
                ) == refer
            if not mask.any():
                return (False, "El frame no aparece en el CSV del clasificador")

            # Backup puntual (una sola copia .bak, sin timestamp)
            if os.path.exists(path):
                shutil.copy2(path, path + ".bak")
            report.loc[mask, "categoria"] = nueva
            report.to_csv(path, index=False)
            return (True, "")
        except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
            return (False, str(exc))

    def resumen_categorias(self, categories: dict[str, str]) -> dict[str, int]:
        """{grupo: cantidad} — buenas / degradadas / sin_clasificar."""
        resumen = {"buenas": 0, "degradadas": 0, "sin_clasificar": 0}
        for categoria in categories.values():
            c = str(categoria or "").strip().casefold()
            if c in {"buenas", "buena", "good", "good_frames"}:
                resumen["buenas"] += 1
            elif c in {
                "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
                "blurred", "bad", "poor",
            }:
                resumen["degradadas"] += 1
            else:
                resumen["sin_clasificar"] += 1
        return resumen
