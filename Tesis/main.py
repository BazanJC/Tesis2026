from pathlib import Path

import flet as ft
from configs.app_config import AppConfig
from core.logger import get_logger
from core.error_handler import GlobalErrorHandler
from core.state import AppState
import runtime_imports

logger = get_logger("App")

def main(page: ft.Page):
    try:
        page.assets_dir = "assets"

        if page.platform in (ft.PagePlatform.WINDOWS,
                              ft.PagePlatform.LINUX,
                              ft.PagePlatform.MACOS):
            page.window.icon     = str(
                Path(__file__).resolve().parent / "assets" / "icon.ico"
            )
            page.window.width     = AppConfig.DEFAULT_SCREEN["width"]
            page.window.height    = AppConfig.DEFAULT_SCREEN["height"]
            page.window.left      = 100
            page.window.top       = 50
            page.window.maximized = True

        from configs.theme import LIGHT_THEME, DARK_THEME
        page.theme      = LIGHT_THEME
        page.dark_theme = DARK_THEME
        page.theme_mode = AppConfig.THEME_MODE

        from core.i18n import I18n
        I18n.load("es")

        # ← sin picker aquí, ya no se necesita

        from core.router import Router
        from configs.routes import routes

        router = Router(page)
        router.navigate("/")

        logger.info("Aplicación iniciada con éxito")

    except Exception as e:
        GlobalErrorHandler.handle(page, e)

ft.run(main)