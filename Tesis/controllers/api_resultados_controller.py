# controllers/api_resultados_controller.py

import os
import glob
import pandas as pd
from core.state import AppState


class ApiResultadosController:

    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_astrometry_dir(self) -> str:
        return os.path.join(self.get_carpeta(),
                            "astrometry_output")

    def get_fits_dir(self) -> str:
        """Busca archivos FITS en múltiples ubicaciones posibles"""
        astrometry_dir = self.get_astrometry_dir()
        
        # Posibles ubicaciones donde pueden estar los archivos
        posibles_ubicaciones = [
            astrometry_dir,  # Directamente en astrometry_output
            os.path.join(astrometry_dir, "fits_descargados"),  # Subcarpeta fits_descargados
            os.path.join(astrometry_dir, "astrometry_results"),  # Subcarpeta astrometry_results
        ]
        
        # Retornar la primera que exista
        for ubicacion in posibles_ubicaciones:
            if os.path.exists(ubicacion):
                return ubicacion
        
        # Si ninguna existe, retornar la original
        return os.path.join(astrometry_dir, "fits_descargados")

    def get_calibration_path(self) -> str:
        return os.path.join(self.get_astrometry_dir(),
                            "calibracion_astrometrica.csv")

    def setup_dirs(self):
        os.makedirs(self.get_astrometry_dir(), exist_ok=True)
        os.makedirs(os.path.join(self.get_astrometry_dir(), "fits_descargados"), exist_ok=True)

    def cargar_calibracion(self) -> pd.DataFrame | None:
        path = self.get_calibration_path()
        if not os.path.exists(path):
            return None
        try:
            df = pd.read_csv(path)
            return df if not df.empty else None
        except Exception:
            return None

    def cargar_fits_files(self) -> list[str]:
        """Carga archivos FITS de todas las ubicaciones posibles"""
        fits_dir = self.get_fits_dir()
        
        if not os.path.exists(fits_dir):
            return []
        
        archivos = []
        # Buscar en múltiples patrones
        for pat in ['*.fits', '*.fit', '*.FITS', '*.FIT', 'wcs.fits', 'new-image.fits', 'rdls.fits', 'corr.fits']:
            encontrados = glob.glob(os.path.join(fits_dir, pat))
            archivos.extend(encontrados)
        
        # También buscar archivos que puedan estar en subcarpetas de jobs
        job_pattern = os.path.join(fits_dir, "job_*")
        for job_dir in glob.glob(job_pattern):
            if os.path.isdir(job_dir):
                for pat in ['*.fits', '*.fit']:
                    archivos.extend(glob.glob(os.path.join(job_dir, pat)))
        
        # Deduplicar por basename
        seen, result = set(), []
        for f in archivos:
            b = os.path.basename(f)
            if b not in seen:
                seen.add(b)
                result.append(f)
        
        # Ordenar por nombre
        return sorted(result)

    def get_calibracion_para(self, df: pd.DataFrame,
                             archivo: str
                             ) -> dict | None:
        if df is None or archivo is None:
            return None
        fila = df[df['Archivo_FITS'] == archivo]
        if fila.empty:
            return None
        return fila.iloc[0].to_dict()

    def get_coords(self, df: pd.DataFrame,
                   archivo: str
                   ) -> tuple[float, float, float] | None:
        """Retorna (ra, dec, radio) para generar el mapa."""
        cal = self.get_calibracion_para(df, archivo)
        if cal is None:
            return None
        try:
            return (
                float(cal['RA_decimal']),
                float(cal['DEC_decimal']),
                float(cal['Radio_grados']),
            )
        except (KeyError, ValueError, TypeError):
            return None