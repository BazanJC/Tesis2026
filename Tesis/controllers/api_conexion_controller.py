import os
import glob
import threading
import pandas as pd
from core.state import AppState
from services.api_key_manager import ApiKeyManager
from services.astrometry_client import AstrometryAPI


class ApiConexionController:

    def __init__(self):
        self._api      = None
        self._thread   = None
        self._running  = False
        self.fits_path = None
        self.output_dir = None

    # ── API Key ───────────────────────────────────────────────
    def get_api_key(self) -> str:
        return ApiKeyManager.load()

    def get_api_key_masked(self) -> str:
        return ApiKeyManager.mask(self.get_api_key())

    def save_api_key(self, key: str) -> tuple[bool, str]:
        if not ApiKeyManager.is_valid(key):
            return False, "api_conexion.api_key_invalida"
        ok = ApiKeyManager.save(key)
        return ok, "api_conexion.api_key_guardada" if ok else "Error al guardar"

    # ── Directorio y CSV ──────────────────────────────────────
    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_csv_path(self) -> str:
        if AppState.clasificacion_csv:
            return AppState.clasificacion_csv
        return self._buscar_csv()

    def _buscar_csv(self) -> str:
        carpeta = self.get_carpeta()
        if not carpeta:
            return ""
        res = os.path.join(carpeta, "resultados_fits")
        if not os.path.exists(res):
            return ""
        files = glob.glob(os.path.join(res, "resultados_fits_*.csv"))
        return max(files, key=os.path.getmtime) if files else ""

    def cargar_csv(self) -> pd.DataFrame | None:
        path = self.get_csv_path()
        if not path or not os.path.exists(path):
            return None
        try:
            return pd.read_csv(path)
        except Exception:
            return None

    def find_first_good_fits(self, df: pd.DataFrame) -> str | None:
        carpeta = self.get_carpeta()
        if df is None or carpeta is None:
            return None
        try:
            buenas = df[df['categoria'].str.lower() == 'buenas']
            if buenas.empty:
                return None
            nombre = buenas.iloc[0]['archivo']
            path   = os.path.join(carpeta, nombre)
            return path if os.path.exists(path) else None
        except Exception:
            return None

    def setup_output_dir(self) -> str:
        carpeta = self.get_carpeta()
        out = os.path.join(carpeta, "astrometry_output")
        os.makedirs(out, exist_ok=True)
        self.output_dir = out
        return out

    # ── Procesamiento ─────────────────────────────────────────
    def iniciar_procesamiento(self, fits_path: str, output_dir: str,
                              on_log, on_done):
        """Lanza el procesamiento en hilo separado."""
        api_key = self.get_api_key()
        self._api     = AstrometryAPI(api_key=api_key,
                                      output_directory=output_dir)
        self._running = True

        def _run():
            try:
                ok = self._api.process_fits_image(fits_path, output_dir)
                # Flush mensajes finales
                for msg in self._api.get_status_messages():
                    on_log(msg)
                on_done(ok, None)
            except Exception as e:
                on_done(False, str(e))
            finally:
                self._running = False

        def _poll_logs():
            import time
            last = 0
            while self._running:
                msgs = self._api.get_status_messages()
                for msg in msgs[last:]:
                    on_log(msg)
                last = len(msgs)
                time.sleep(0.5)

        self._thread = threading.Thread(target=_run, daemon=True)
        poll_t       = threading.Thread(target=_poll_logs, daemon=True)
        self._thread.start()
        poll_t.start()

    def is_running(self) -> bool:
        return self._running