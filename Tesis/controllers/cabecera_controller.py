import os
from core.state import AppState
from services.fits_manager import FitsManager


class CabeceraController:
    def __init__(self):
        self.manager = FitsManager()

    def get_title(self):
        return "Cabecera"

    def inicializar(self) -> tuple[bool, str]:
        """Carga CSV y header FITS de la primera imagen buena."""
        carpeta = AppState.shared_text
        if not carpeta:
            return False, "No hay directorio seleccionado"

        self.manager.set_folder_path(carpeta)

        ok, msg = self.manager.load_csv_results()
        if not ok:
            return False, msg

        ok, result = self.manager.load_fits_header()
        return ok, result

    def get_header(self):
        return self.manager.header_data

    def get_archivo(self) -> str:
        path = self.manager.first_good_image_path
        return os.path.basename(path) if path else ""

    def get_campos_interes(self) -> list:
        return self.manager.campos_interes

    def get_restricted(self) -> list:
        return self.manager.get_restricted_fields()

    def guardar_cambios(self, edited: dict) -> tuple[bool, str]:
        return self.manager.save_header_changes(edited)

    def agregar_campo(self, key: str, value: str,
                      comment: str = "") -> tuple[bool, str]:
        return self.manager.add_new_field(key, value, comment)

    def eliminar_campo(self, key: str) -> tuple[bool, str]:
        return self.manager.delete_field(key)

    def recargar_header(self) -> tuple[bool, object]:
        return self.manager.load_fits_header()

    def cleanup(self):
        self.manager.cleanup()