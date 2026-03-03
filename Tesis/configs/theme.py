import flet as ft

# ─── Temas Flet completos ──────────────────────────────────────────
LIGHT_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.BLUE_700,
        secondary=ft.Colors.TEAL_400,
        surface=ft.Colors.GREY_50,
        error=ft.Colors.RED_600,
        on_primary=ft.Colors.WHITE,
        on_secondary=ft.Colors.WHITE,
        on_surface=ft.Colors.GREY_900,
        on_error=ft.Colors.WHITE,
    ),
    font_family="Arial",
    use_material3=True,
)

DARK_THEME = ft.Theme(
    color_scheme=ft.ColorScheme(
        primary=ft.Colors.BLUE_300,
        secondary=ft.Colors.TEAL_300,
        surface=ft.Colors.GREY_900,
        error=ft.Colors.RED_300,
        on_primary=ft.Colors.GREY_900,
        on_secondary=ft.Colors.GREY_900,
        on_surface=ft.Colors.GREY_100,
        on_error=ft.Colors.GREY_900,
    ),
    font_family="Arial",
    use_material3=True,
)

# ─── Colores por tema ─────────────────────────────────────────────
LIGHT_COLORS = {
    "primary":       ft.Colors.BLUE_700,
    "secondary":     ft.Colors.TEAL_400,
    "background":    ft.Colors.WHITE_70,
    "surface":       ft.Colors.WHITE_70,
    "text":          ft.Colors.GREY_800,
    "text_primary":  ft.Colors.BLUE_800,
    "text_secondary":ft.Colors.TEAL_600,
    "panel_bg":      ft.Colors.BLUE_50,
    "panel_border":  ft.Colors.BLUE_100,
    "button_bg":     ft.Colors.BLUE_600,
    "button_text":   ft.Colors.WHITE,
    "outline_color": ft.Colors.BLUE_600,
    "outline_border":ft.Colors.BLUE_200,
    "icon_color":    ft.Colors.AMBER_500,
    "success_color": ft.Colors.GREEN_600,
    "error_color":   ft.Colors.RED_500,
    "accent":        ft.Colors.INDIGO_300,
}

DARK_COLORS = {
    "primary":       ft.Colors.BLUE_300,
    "secondary":     ft.Colors.TEAL_300,
    "background":    ft.Colors.GREY_900,
    "surface":       ft.Colors.GREY_800,
    "text":          ft.Colors.GREY_200,
    "text_primary":  ft.Colors.BLUE_200,
    "text_secondary":ft.Colors.TEAL_200,
    "panel_bg":      ft.Colors.BLUE_900,
    "panel_border":  ft.Colors.BLUE_700,
    "button_bg":     ft.Colors.BLUE_700,
    "button_text":   ft.Colors.GREY_100,
    "outline_color": ft.Colors.BLUE_200,
    "outline_border":ft.Colors.BLUE_400,
    "icon_color":    ft.Colors.AMBER_300,
    "success_color": ft.Colors.GREEN_400,
    "error_color":   ft.Colors.RED_400,
    "accent":        ft.Colors.INDIGO_200,
}

def get_colors(page: ft.Page) -> dict:
    """Retorna el dict de colores según el tema activo."""
    if page.theme_mode == ft.ThemeMode.LIGHT:
        return LIGHT_COLORS
    return DARK_COLORS

# ─── Dimensiones ──────────────────────────────────────────────────
class Sizes:
    RAIL_WIDTH         = 250
    RAIL_WIDTH_COMPACT = 100
    PAGE_PADDING       = 30
    CARD_PADDING       = 20
    SECTION_SPACING    = 20
    CARD_RADIUS        = 15
    TITLE_SIZE         = 28
    SUBTITLE_SIZE      = 18
    BODY_SIZE          = 16
    CAPTION_SIZE       = 12
    CONTENT_WIDTH      = 1300
    CONTAINER_WIDTH    = 1800
    CONTAINER_HEIGHT   = 800