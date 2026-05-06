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
        """
        ✅ Busca archivos en fits_descargados/ primero,
        si no tiene archivos usa astrometry_output/ directamente.
        """
        fits_sub = os.path.join(self.get_astrometry_dir(),
                                "fits_descargados")
        if os.path.exists(fits_sub):
            files = [f for f in os.listdir(fits_sub)
                     if f.lower().endswith(
                         ('.fits', '.fit', '.fts'))]
            if files:
                return fits_sub
        return self.get_astrometry_dir()

    def get_calibration_path(self) -> str:
        return os.path.join(self.get_astrometry_dir(),
                            "calibracion_astrometrica.csv")

    def setup_dirs(self):
        os.makedirs(self.get_astrometry_dir(), exist_ok=True)
        fits_sub = os.path.join(self.get_astrometry_dir(),
                                "fits_descargados")
        os.makedirs(fits_sub, exist_ok=True)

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
        """
        ✅ Busca en astrometry_output/ y fits_descargados/
        """
        archivos = []
        base = self.get_astrometry_dir()

        directorios = [base]
        fits_sub = os.path.join(base, "fits_descargados")
        if os.path.exists(fits_sub):
            directorios.append(fits_sub)

        for directorio in directorios:
            for pat in ['*.fits', '*.fit',
                        '*.FITS', '*.FIT']:
                archivos.extend(
                    glob.glob(os.path.join(directorio, pat)))

        # Deduplicar por basename
        seen, result = set(), []
        for f in archivos:
            b = os.path.basename(f)
            if b not in seen:
                seen.add(b)
                result.append(f)
        return sorted(result)

    def get_calibracion_para(self, df: pd.DataFrame,
                             archivo: str) -> dict | None:
        if df is None or archivo is None:
            return None
        try:
            fila = df[df['Archivo_FITS'] == archivo]
            if fila.empty:
                return None
            return fila.iloc[0].to_dict()
        except Exception:
            return None

    def get_coords(self, df: pd.DataFrame,
                   archivo: str
                   ) -> tuple[float, float, float] | None:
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