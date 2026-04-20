import os
import glob
import shutil
import pandas as pd
from core.state import AppState


class ValidacionController:
    def __init__(self):
        pass

    def get_title(self):
        return "Validación"

    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_csv_path(self) -> str:
        """Usa el CSV generado por el clasificador desde AppState."""
        if AppState.clasificacion_csv:
            return AppState.clasificacion_csv
        return self._buscar_csv_reciente()

    def _buscar_csv_reciente(self) -> str:
        carpeta = self.get_carpeta()
        if not carpeta:
            return ""
        resultados = os.path.join(carpeta, "resultados_fits")
        if not os.path.exists(resultados):
            return ""
        archivos = glob.glob(os.path.join(resultados, "resultados_fits_*.csv"))
        if not archivos:
            return ""
        return max(archivos, key=os.path.getmtime)

    def cargar_csv(self) -> pd.DataFrame | None:
        path = self.get_csv_path()
        if not path or not os.path.exists(path):
            return None
        try:
            return pd.read_csv(path)
        except Exception as e:
            print(f"Error al cargar CSV: {e}")
            return None

    def guardar_csv(self, df: pd.DataFrame) -> bool:
        path = self.get_csv_path()
        if not path:
            return False
        try:
            # Backup antes de guardar
            if os.path.exists(path):
                shutil.copy2(path, path + ".bak")
            df.to_csv(path, index=False)
            return True
        except Exception as e:
            print(f"Error al guardar CSV: {e}")
            return False

    def get_categoria_color(self, categoria: str) -> str:
        c = (categoria or "").lower()
        if c == "buenas":             return "green"
        if c in ("malas", "borrosas"): return "red"
        if c == "sin_estrellas":      return "amber"
        return "grey"