# controllers/seleccion_estrellas_controller.py
"""
Controller para la vista de selección de estrellas.
Maneja toda la lógica de datos: carga CSV, imagen FITS,
cálculo de ZP global y guardado.
"""

import os
import glob
import numpy as np
import pandas as pd
from astropy.io import fits
from core.state import AppState


class SeleccionEstrellasController:

    def __init__(self):
        self._df:       pd.DataFrame | None = None
        self._img_data: np.ndarray | None   = None
        self._csv_path: str                 = ""
        self._img_path: str                 = ""

        self._refs:    set      = set()
        self._estudio: int|None = None

    # ── Directorios ───────────────────────────────────────────
    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_astrometry_dir(self) -> str:
        return os.path.join(self.get_carpeta(),
                            "astrometry_output")

    # ── Carga ─────────────────────────────────────────────────
    def cargar_datos(self) -> tuple[bool, str]:
        """
        Carga el CSV y la imagen FITS.
        Retorna (ok, mensaje).
        """
        carpeta = self.get_carpeta()
        if not carpeta:
            return False, "No hay directorio seleccionado"

        # CSV de la vista anterior
        csv = os.path.join(self.get_astrometry_dir(),
                           "resultados_fotometria.csv")
        if not os.path.exists(csv):
            return False, f"CSV no encontrado: {csv}"

        try:
            self._df       = pd.read_csv(csv)
            self._csv_path = csv
        except Exception as e:
            return False, f"Error leyendo CSV: {e}"

        # Agregar columnas nuevas si no existen
        for col, val in [
            ('rol_estrella',  'ninguno'),
            ('es_referencia', False),
            ('es_estudio',    False),
            ('zp_global',     np.nan),
            ('zp_error',      np.nan),
            ('mag_calibrada', np.nan),
            ('error_total',   np.nan),
        ]:
            if col not in self._df.columns:
                self._df[col] = val

        # Imagen FITS — primera buena del CSV clasificación
        ok_img, msg_img = self._cargar_imagen()
        if not ok_img:
            print(f"[SeleccionCtrl] Imagen: {msg_img}")

        return True, (f"CSV cargado: {len(self._df)} estrellas")

    def _cargar_imagen(self) -> tuple[bool, str]:
        carpeta = self.get_carpeta()
        res_dir = os.path.join(carpeta, "resultados_fits")

        if os.path.exists(res_dir):
            csvs = glob.glob(
                os.path.join(res_dir,
                             "resultados_fits_*.csv"))
            if csvs:
                clas_csv = max(csvs,
                               key=os.path.getmtime)
                try:
                    df_c   = pd.read_csv(clas_csv)
                    buenas = df_c[
                        df_c['categoria'].str.lower()
                        == 'buenas']
                    if not buenas.empty:
                        nombre = buenas.iloc[0]['archivo']
                        path   = os.path.join(
                            carpeta, nombre)
                        if os.path.exists(path):
                            self._img_path = path
                            return self._leer_fits(path)
                except Exception as e:
                    return False, str(e)

        return False, "No se encontró imagen de referencia"

    def _leer_fits(self, path: str) -> tuple[bool, str]:
        try:
            with fits.open(path, memmap=False) as h:
                data = h[0].data
                if data is None and len(h) > 1:
                    data = h[1].data
                if data is None:
                    return False, "Sin datos en FITS"

                if data.ndim == 2:
                    self._img_data = data.astype(np.float64)
                elif data.ndim == 3:
                    if data.shape[0] == 3:
                        self._img_data = (
                            0.299*data[0] +
                            0.587*data[1] +
                            0.114*data[2]).astype(np.float64)
                    else:
                        self._img_data = data[0].astype(
                            np.float64)
                elif data.ndim == 4:
                    self._img_data = data[0,0].astype(
                        np.float64)
                else:
                    return False, f"Shape no soportado: {data.shape}"

            return True, f"Imagen cargada: {os.path.basename(path)}"
        except Exception as e:
            return False, str(e)

    # ── Getters ───────────────────────────────────────────────
    def get_df(self) -> pd.DataFrame | None:
        return self._df

    def get_img_data(self) -> np.ndarray | None:
        return self._img_data

    def get_csv_path(self) -> str:
        return self._csv_path

    def get_img_path(self) -> str:
        return self._img_path

    def tiene_datos(self) -> bool:
        return self._df is not None and len(self._df) > 0

    def tiene_imagen(self) -> bool:
        return self._img_data is not None

    # ── Selección ─────────────────────────────────────────────
    def get_refs(self) -> set:
        return self._refs

    def get_estudio(self) -> int | None:
        return self._estudio

    def puede_ser_referencia(self, eid: int) -> bool:
        """True si la estrella tiene mag_catalogo válida."""
        if self._df is None:
            return False
        mask = self._df['id'] == eid
        if not mask.any():
            return False
        mc = self._df[mask].iloc[0].get(
            'mag_catalogo', np.nan)
        try:
            return pd.notna(mc) and not np.isnan(float(mc))
        except Exception:
            return False

    def toggle_referencia(self,
                          eid: int) -> tuple[bool, str]:
        """
        Agrega o quita una estrella de referencia.
        Retorna (ok, mensaje).
        """
        if not self.puede_ser_referencia(eid):
            return False, (f"#{eid} no tiene mag catálogo"
                           f" — no puede ser referencia")
        if eid == self._estudio:
            return False, f"#{eid} ya es estrella de estudio"

        if eid in self._refs:
            self._refs.discard(eid)
            return True, f"#{eid} quitada de referencias"
        else:
            self._refs.add(eid)
            return True, f"#{eid} agregada como referencia"

    def set_estudio(self, eid: int) -> tuple[bool, str]:
        """
        Establece la estrella de estudio.
        Retorna (ok, mensaje).
        """
        if eid in self._refs:
            return False, f"#{eid} ya es referencia"
        if self._estudio == eid:
            self._estudio = None
            return True, "Estrella de estudio deseleccionada"
        self._estudio = eid
        return True, f"#{eid} establecida como estudio"

    def limpiar_seleccion(self):
        self._refs.clear()
        self._estudio = None
        AppState.selected_reference_ids = set()
        AppState.selected_study_id = None
        AppState.field_validated = False
        AppState.field_summary = {}

    def build_field_summary(self) -> dict:
        """Resumen útil para la siguiente vista de tracking."""
        if self._df is None:
            return {}

        refs = self.get_refs()
        estudio = self.get_estudio()
        zp_g, zp_e, n_zp = self.calcular_zp_global()
        ok, msg = self.validar_seleccion()

        resumen = {
            "total_estrellas": len(self._df),
            "n_referencias": len(refs),
            "referencias": sorted(refs),
            "estrella_estudio": estudio,
            "zp_global": float(zp_g) if pd.notna(zp_g) else None,
            "zp_error": float(zp_e) if pd.notna(zp_e) else None,
            "n_zp": int(n_zp),
            "campo_valido": ok,
            "mensaje": msg,
            "imagen_referencia": self._img_path or AppState.reference_image_path,
            "catalogo_path": self._csv_path,
        }
        AppState.field_summary = resumen
        return resumen

    def confirmar_validacion(self) -> tuple[bool, str]:
        """Guarda el estado de la selección para que la siguiente vista pueda usarlo."""
        ok, msg = self.validar_seleccion()
        if not ok:
            AppState.field_validated = False
            return False, msg

        if self._csv_path:
            guardado_ok, guardado_msg = self.guardar_csv()
            if not guardado_ok:
                AppState.field_validated = False
                return False, guardado_msg

        AppState.selected_reference_ids = set(self._refs)
        AppState.selected_study_id = self._estudio
        AppState.reference_image_path = self._img_path
        AppState.reference_image_name = os.path.basename(self._img_path) if self._img_path else ""
        AppState.field_catalog_path = self._csv_path
        AppState.field_validated = True
        AppState.field_summary = self.build_field_summary()
        return True, "Campo validado y listo para tracking"

    # ── ZP Global ─────────────────────────────────────────────
    def calcular_zp_global(self) -> tuple[float, float, int]:
        """
        Calcula ZP global con sigma-clipping de las refs.
        Retorna (zp_global, zp_error, n_usadas).
        """
        if self._df is None or len(self._refs) == 0:
            return np.nan, np.nan, 0

        zps = []
        for rid in self._refs:
            mask = self._df['id'] == rid
            if not mask.any():
                continue
            row = self._df[mask].iloc[0]
            zp  = row.get('zp_individual', np.nan)
            try:
                if pd.notna(zp) and not np.isnan(float(zp)):
                    zps.append(float(zp))
            except Exception:
                pass

        if not zps:
            return np.nan, np.nan, 0
        if len(zps) == 1:
            return float(zps[0]), np.nan, 1

        arr = np.array(zps)
        for _ in range(3):
            med = np.median(arr)
            std = np.std(arr)
            if std == 0:
                break
            arr = arr[np.abs(arr - med) < 2.5 * std]
            if len(arr) < 2:
                break

        zp_g = float(np.median(arr))
        zp_e = float(np.std(arr) / np.sqrt(len(arr)))
        return zp_g, zp_e, len(arr)

    def validar_seleccion(self) -> tuple[bool, str]:
        """Valida que la selección sea completa."""
        if len(self._refs) < 3:
            falta = 3 - len(self._refs)
            return False, (f"Faltan {falta} "
                           f"estrella(s) de referencia")
        if self._estudio is None:
            return False, "Falta seleccionar estrella de estudio"
        return True, "Selección completa"

    # ── Guardar ───────────────────────────────────────────────
    def guardar_csv(self) -> tuple[bool, str]:
        """
        Sobreescribe resultados_fotometria.csv con
        columnas de rol y calibración.
        """
        ok, msg = self.validar_seleccion()
        if not ok:
            return False, msg

        zp_g, zp_e, n_zp = self.calcular_zp_global()
        df = self._df.copy()

        for idx, row in df.iterrows():
            eid = row['id']

            # Rol
            if eid in self._refs:
                df.at[idx, 'rol_estrella']  = 'referencia'
                df.at[idx, 'es_referencia'] = True
                df.at[idx, 'es_estudio']    = False
            elif eid == self._estudio:
                df.at[idx, 'rol_estrella']  = 'estudio'
                df.at[idx, 'es_referencia'] = False
                df.at[idx, 'es_estudio']    = True
            else:
                df.at[idx, 'rol_estrella']  = 'ninguno'
                df.at[idx, 'es_referencia'] = False
                df.at[idx, 'es_estudio']    = False

            # ZP global para todas
            df.at[idx, 'zp_global'] = zp_g
            df.at[idx, 'zp_error']  = zp_e

            # Magnitud calibrada
            mag_i = row.get('mag_instrumental', np.nan)
            err_m = row.get('error_mag', np.nan)
            try:
                if pd.notna(mag_i) and pd.notna(zp_g):
                    df.at[idx, 'mag_calibrada'] = (
                        float(mag_i) + float(zp_g))
                if pd.notna(err_m) and pd.notna(zp_e):
                    df.at[idx, 'error_total'] = np.sqrt(
                        float(err_m)**2 + float(zp_e)**2)
            except Exception:
                pass

        try:
            df.to_csv(self._csv_path, index=False)
            self._df = df
            return True, (
                f"CSV guardado — "
                f"ZP={zp_g:.4f}±{zp_e:.4f} (N={n_zp})")
        except Exception as e:
            return False, f"Error al guardar: {e}"