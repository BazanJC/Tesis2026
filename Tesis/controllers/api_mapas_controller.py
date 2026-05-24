# controllers/api_mapas_controller.py
import os
import glob
import threading
import pandas as pd
from core.state import AppState
from services.fotometria_service import FotometriaLogic

class ApiMapasController:

    def __init__(self):
        self._logic   = None
        self._thread  = None
        self._running = False

    # ── Directorios ───────────────────────────────────────────
    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_astrometry_dir(self) -> str:
        return os.path.join(self.get_carpeta(),
                            "astrometry_output")

    def get_fits_dir(self) -> str:
        """
        Busca en fits_descargados/ primero.
        Si no tiene archivos usa astrometry_output/.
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

    def setup_dirs(self):
        os.makedirs(self.get_astrometry_dir(), exist_ok=True)
        fits_sub = os.path.join(self.get_astrometry_dir(),
                                "fits_descargados")
        os.makedirs(fits_sub, exist_ok=True)

    # ── Búsqueda de archivos ──────────────────────────────────
    def _buscar(self, patterns: list,
                base: str) -> str | None:
        """Busca en base/ y base/fits_descargados/."""
        directorios = [base]
        fits_sub = os.path.join(base, "fits_descargados")
        if os.path.exists(fits_sub):
            directorios.append(fits_sub)

        for directorio in directorios:
            for pat in patterns:
                files = glob.glob(
                    os.path.join(directorio, pat))
                if files:
                    return files[0]
        return None

    def get_archivo_corr(self) -> str | None:
        return self._buscar(
            ["corr_file.fits", "*corr*.fits", "*.corr"],
            self.get_astrometry_dir())

    def get_archivo_imagen(self) -> str | None:
        """
        Busca imagen principal evitando archivos auxiliares
        (corr, wcs, rdls, axy).
        Orden de preferencia:
          1. new_fits_file.fits
          2. *new*.fits / *new-image*.fits
          3. *solved*.fits
          4. cualquier .fits que no sea auxiliar
        """
        base = self.get_astrometry_dir()
        directorios = [base]
        fits_sub = os.path.join(base, "fits_descargados")
        if os.path.exists(fits_sub):
            directorios.append(fits_sub)

        auxiliares = ['corr', 'wcs', 'rdls',
                      'axy', 'calibra']

        prioridad = [
            ["new_fits_file.fits"],
            ["*new*.fits", "*new-image*.fits"],
            ["*solved*.fits"],
        ]

        for pats in prioridad:
            for directorio in directorios:
                for pat in pats:
                    files = glob.glob(
                        os.path.join(directorio, pat))
                    files = [
                        f for f in files
                        if not any(
                            kw in os.path.basename(f).lower()
                            for kw in auxiliares)
                    ]
                    if files:
                        return files[0]

        # Fallback: cualquier FITS no auxiliar
        for directorio in directorios:
            for f in glob.glob(
                    os.path.join(directorio, "*.fits")):
                bn = os.path.basename(f).lower()
                if not any(kw in bn for kw in auxiliares):
                    return f
        return None

    def get_archivo_wcs(self) -> str | None:
        return self._buscar(
            ["wcs_file.fits", "*wcs*.fits"],
            self.get_astrometry_dir())

    def cargar_fits_files(self) -> list[str]:
        """Lista todos los FITS en ambos directorios."""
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

        seen, result = set(), []
        for f in archivos:
            b = os.path.basename(f)
            if b not in seen:
                seen.add(b)
                result.append(f)
        return sorted(result)

    def validar_archivos(self) -> tuple[bool, str]:
        carpeta = self.get_carpeta()
        if not carpeta:
            return False, "No hay directorio seleccionado"

        astro_dir = self.get_astrometry_dir()
        if not os.path.exists(astro_dir):
            return False, (
                f"Directorio astrometry_output no existe: "
                f"{astro_dir}")

        corr = self.get_archivo_corr()
        if not corr:
            todos = self.cargar_fits_files()
            lista = (", ".join(
                os.path.basename(f) for f in todos)
                or "ninguno")
            return False, (
                f"Archivo CORR no encontrado. "
                f"Archivos disponibles: {lista}")

        img = self.get_archivo_imagen()
        if not img:
            return False, (
                "Archivo de imagen FITS no encontrado")

        return True, "OK"

    # ── Análisis ──────────────────────────────────────────────
    def iniciar_analisis(self, on_status, on_progress,
                         on_done, on_error=None):

        self._logic = FotometriaLogic(verbose=True)
        self._logic.set_callbacks(
            on_status_update=lambda m: on_status(m),
            on_progress_update=lambda p, m: on_progress(p, m),
            on_error=lambda e: (on_error(e)
                                if on_error else None),
        )
        self._running = True

        corr = self.get_archivo_corr()
        img  = self.get_archivo_imagen()
        wcs  = self.get_archivo_wcs()

        print(f"[Mapas] CORR: {corr}")
        print(f"[Mapas] IMG:  {img}")
        print(f"[Mapas] WCS:  {wcs}")

        def _run():
            try:
                result = self._logic.analisis_completo(
                    corr, img, wcs)
                ok = (result is not None
                      and len(result) > 0)
                on_done(ok,
                        None if ok else "Sin resultados")
            except Exception as ex:
                import traceback
                traceback.print_exc()
                on_done(False, str(ex))
            finally:
                self._running = False

        self._thread = threading.Thread(
            target=_run, daemon=True)
        self._thread.start()

    def tiene_datos(self) -> bool:
        return (self._logic is not None
                and self._logic.tiene_datos())

    def get_logic(self):
        return self._logic

    # ── Guardar CSV ───────────────────────────────────────────
    def guardar_csv(self) -> str | None:
        if not self.tiene_datos():
            return None
        path = os.path.join(
            self.get_astrometry_dir(),
            "resultados_fotometria.csv")
        ok = self._logic.guardar_resultados(path)
        return path if ok else None

    # ── Gráficas ──────────────────────────────────────────────
    def _output_path(self, nombre: str) -> str:
        import time as _t
        ts = int(_t.time())
        return os.path.join(
            self.get_astrometry_dir(),
            f"{nombre}_{ts}.png")

    def generar_grafico(self, output_path: str = None,
                        max_estrellas: int = 60) -> bool:
        if not self.tiene_datos():
            return False
        try:
            out = output_path or self._output_path("grafico")
            self._logic.generar_grafico_aperturas(
                mostrar_grafico=False,
                output_path=out,
                max_estrellas=max_estrellas)
            return os.path.exists(out)
        except Exception as e:
            print(f"Error gráfico aperturas: {e}")
            return False

    def generar_histograma(self,
                           output_path: str = None
                           ) -> str | None:
        if not self.tiene_datos():
            return None
        try:
            out = output_path or self._output_path(
                "histograma")
            return self._logic.generar_histograma_magnitudes(
                output_path=out)
        except Exception as e:
            print(f"Error histograma: {e}")
            return None

    def generar_hr(self,
                   output_path: str = None) -> str | None:
        if not self.tiene_datos():
            return None
        try:
            out = output_path or self._output_path("hr")
            return self._logic.generar_diagrama_hr(
                output_path=out)
        except Exception as e:
            print(f"Error diagrama HR: {e}")
            return None

    def generar_dashboard(self,
                          output_path: str = None
                          ) -> str | None:
        if not self.tiene_datos():
            return None
        try:
            out = output_path or self._output_path(
                "dashboard")
            return self._logic.generar_dashboard(
                output_path=out)
        except Exception as e:
            print(f"Error dashboard: {e}")
            return None

    # ── Eliminar estrellas ────────────────────────────────────
    def eliminar_estrellas(self,
                       ids: list) -> tuple[bool, str]:

        if not self.tiene_datos():
            return False, "Sin datos"

        try:
            logic = self._logic

            # ====================================================
            # Filtrar estrellas eliminadas
            # ====================================================
            nuevo_df = logic.df_resultados[
                ~logic.df_resultados['id'].isin(ids)
            ].copy()

            nuevo_df.reset_index(drop=True, inplace=True)

            # ====================================================
            # Actualizar dataframe interno
            # ====================================================
            logic.df_resultados = nuevo_df

            # ====================================================
            # Recalcular superposiciones
            # ====================================================
            logic.recalcular_superposiciones_tras_eliminacion()

            # ====================================================
            # Guardar CSV actualizado
            # ====================================================
            csv_path = os.path.join(
                self.get_astrometry_dir(),
                "resultados_fotometria.csv"
            )

            logic.df_resultados.to_csv(
                csv_path,
                index=False
            )

            return (
                True,
                f"Eliminadas {len(ids)} estrella(s) "
                f"y CSV actualizado"
            )

        except Exception as ex:
            import traceback
            traceback.print_exc()
            return False, str(ex)
    # ── Resúmenes ─────────────────────────────────────────────
    def get_resumen_fotometrico(self) -> dict:
        if not self.tiene_datos():
            return {}
        return self._logic.obtener_resumen_fotometrico()

    def get_resumen_superposiciones(self) -> dict:
        if not self.tiene_datos():
            return {}
        return self._logic.obtener_resumen_superposiciones()

    def get_datos_csv(self):
        if not self.tiene_datos():
            return None
        return self._logic.df_resultados.copy()