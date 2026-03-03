import json
from pathlib import Path
from core.state import AppState
import flet as ft

class I18n:
    translations = {}

    @classmethod
    def load(cls, lang):
        current_file = Path(__file__).resolve()
        base_path = current_file.parent.parent
        path = base_path / "configs" / "languages" / f"{lang}.json"
        cls.translations = json.loads(path.read_text(encoding="utf-8"))
        AppState.language = lang

    @classmethod
    def t(cls, key):
        value = cls.translations
        for k in key.split("."):
            value = value.get(k)
            if value is None:
                return key
        return value


class T(ft.Text):
    """
    Text reactivo al idioma.
    Uso: T("bienvenida.titulo", size=24, weight=ft.FontWeight.BOLD)
    """
    _instances: list = []

    def __init__(self, key: str, **kwargs):
        self._key = key
        super().__init__(value=I18n.t(key), **kwargs)
        T._instances.append(self)

    @classmethod
    def refresh_all(cls):
        for inst in cls._instances:
            try:
                inst.value = I18n.t(inst._key)
            except Exception:
                pass


class BT:
    """
    Registro de botones reactivos al idioma.
    Uso:
        btn = ft.FilledButton(I18n.t("bienvenida.siguiente"))
        BT.register(btn, "bienvenida.siguiente")
    """
    _items: list = []

    @classmethod
    def register(cls, control, key: str, attr: str = "text"):
        cls._items.append((control, key, attr))

    @classmethod
    def refresh_all(cls):
        for control, key, attr in cls._items:
            try:
                setattr(control, attr, I18n.t(key))
            except Exception:
                pass
