import os
import glob
import numpy as np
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

    def cargar_coordenadas_locales(
        self,
    ) -> tuple[list[tuple[float, float]] | None, str]:
        """Lee coordenadas de estrellas del archivo CORR como respaldo local."""
        base = self.get_astrometry_dir()
        directorios = [base, os.path.join(base, "fits_descargados")]
        patrones = ["corr_file.fits", "*corr*.fits", "*.corr"]
        errores = []

        for directorio in directorios:
            for patron in patrones:
                for path in glob.glob(os.path.join(directorio, patron)):
                    try:
                        from astropy.io import fits

                        with fits.open(path, memmap=False) as hdul:
                            tabla = next(
                                (hdu.data for hdu in hdul[1:]
                                 if hdu.data is not None
                                 and getattr(hdu.data, "dtype", None) is not None
                                 and hdu.data.dtype.names),
                                None,
                            )
                            if tabla is None:
                                errores.append(
                                    f"{os.path.basename(path)} no contiene tabla.")
                                continue
                            columnas = {
                                str(nombre).casefold(): nombre
                                for nombre in tabla.dtype.names
                            }
                        pares = (
                            ("field_ra", "field_dec"),
                            ("ra", "dec"),
                            ("raicrs", "deicrs"),
                            ("index_ra", "index_dec"),
                        )
                        par = next(
                            ((columnas[ra], columnas[dec])
                             for ra, dec in pares
                             if ra in columnas and dec in columnas),
                            None,
                        )
                        if par is None:
                            errores.append(
                                f"{os.path.basename(path)} no contiene RA/Dec.")
                            continue

                        ra = np.asarray(tabla[par[0]], dtype=np.float64)
                        dec = np.asarray(tabla[par[1]], dtype=np.float64)
                        coords = pd.DataFrame(
                            {"ra": ra, "dec": dec}).dropna()
                        coords = coords[
                            coords["ra"].between(0, 360)
                            & coords["dec"].between(-90, 90)
                        ].drop_duplicates()
                        if not coords.empty:
                            return [
                                (float(row.ra), float(row.dec))
                                for row in coords.itertuples(index=False)
                            ], ""
                        errores.append(
                            f"{os.path.basename(path)} no contiene coordenadas válidas.")
                    except (OSError, ValueError, ImportError) as exc:
                        errores.append(
                            f"No se pudo leer {os.path.basename(path)}: {exc}")

        if errores:
            return None, " ".join(errores)
        return None, "No se encontró un archivo CORR con coordenadas locales."