
from models.settings_model import SettingsModel
from core.i18n import I18n

class SettingsController:
    '''
    Controller for settings page
    '''

    def __init__(self, model=None):
        self.model = model or SettingsModel

    def get_title(self):
        return I18n.t("settings.title")
