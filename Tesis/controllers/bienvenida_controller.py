from models.bienvenida_model import BienvenidaModel

class BienvenidaController:
    """
    Controller for bienvenida page
    """

    def __init__(self, model=None):
        self.model = model or BienvenidaModel

    def get_title(self):
        return "Bienvenida"
