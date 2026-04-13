import os
from models.seleccion_model import SeleccionModel
from core.state import AppState

class SeleccionController:
    def __init__(self, model=None):
        self.model = model or SeleccionModel

    def get_title(self):
        return "Selección"

    def set_carpeta(self, path: str):
        AppState.shared_text = path

    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def contar_fits(self, path: str) -> int:
        if not path or not os.path.isdir(path):
            return 0
        return len([
            f for f in os.listdir(path)
            if f.lower().endswith((".fits", ".fit", ".fts"))
        ])

    def hay_fits(self, path: str) -> bool:
        return self.contar_fits(path) > 0

    def extraer_carpeta_de_archivo(self, file_path: str) -> str:
        """Extrae el directorio padre de un archivo seleccionado."""
        return os.path.dirname(file_path)