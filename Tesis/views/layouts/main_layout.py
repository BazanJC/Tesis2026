import flet as ft
from core.state import AppState
from core.i18n import I18n, T,BT
from configs.routes import ROUTES
from configs.theme import LIGHT_THEME, DARK_THEME, get_colors, Sizes

class MainLayout(ft.Row):
    def __init__(self, page, content, router):
        super().__init__(expand=True, spacing=0)
        self._page        = page
        self.router       = router
        self.content      = content
        self._ruta_actual = AppState.current_route
        self._build()

    def _build(self):
        self.controls.clear()
        self._rail_container = ft.Container(content=self._build_rail())
        self.controls.append(self._rail_container)
        self.controls.append(ft.VerticalDivider(width=3))
        self.controls.append(
            ft.Container(
                content=self.content,
                expand=True,
                padding=Sizes.PAGE_PADDING,
            )
        )

    def _rebuild_rail(self):
        self._rail_container.content = self._build_rail()
        self._page.update()

    def _build_rail(self):
        colors     = get_colors(self._page)
        nav_routes = [r for r in ROUTES if r.get("show_in_top")]
        paths      = [r["path"] for r in nav_routes]
        selected   = paths.index(self._ruta_actual) if self._ruta_actual in paths else 0

        destinations = [
            ft.NavigationRailDestination(
                icon=r["icon"],
                selected_icon=r["icon"],
                label=I18n.t(r["label"]) if "." in r["label"] else r["label"],
            )
            for r in nav_routes
        ]

        # Toggle tema
        es_oscuro = self._page.theme_mode == ft.ThemeMode.DARK
        btn_tema  = ft.IconButton(
            icon=ft.Icons.LIGHT_MODE if es_oscuro else ft.Icons.DARK_MODE,
            tooltip=I18n.t("theme.light") if es_oscuro else I18n.t("theme.dark"),
            icon_color=colors["text_primary"],
        )

        def toggle_tema(e):
            oscuro = self._page.theme_mode == ft.ThemeMode.DARK
            self._page.theme_mode = ft.ThemeMode.LIGHT if oscuro else ft.ThemeMode.DARK
            self._page.theme      = LIGHT_THEME if oscuro else DARK_THEME
            # ← re-renderiza la vista con los colores nuevos
            self.router.navigate(self._ruta_actual)

        btn_tema.on_click = toggle_tema

        def cambiar_idioma(lang: str):
            I18n.load(lang)
            T.refresh_all()
            BT.refresh_all()
            self._rebuild_rail()
            # ← agrega esta línea, igual que el toggle_tema
            self.router.navigate(self._ruta_actual)

        return ft.NavigationRail(
            selected_index=selected,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=Sizes.RAIL_WIDTH_COMPACT,
            min_extended_width=Sizes.RAIL_WIDTH,
            extended=True,
            group_alignment=-0.9,
            destinations=destinations,
            on_change=lambda e: self.router.navigate(paths[e.control.selected_index]),
            leading=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(height=16),
                    ft.Icon(ft.Icons.STARS,
                            color=colors["icon_color"], size=36),
                    ft.Text(
                        I18n.t("app.name"),
                        size=11,
                        weight=ft.FontWeight.BOLD,
                        color=colors["text_primary"],
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Container(height=8),
                ],
            ),
            trailing=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Divider(),
                    btn_tema,
                    ft.PopupMenuButton(
                        icon=ft.Icons.LANGUAGE,
                        icon_color=colors["text_primary"],
                        items=[
                            ft.PopupMenuItem(
                                content=ft.Row(
                                    [ft.Text("🇪🇸"), ft.Text("Español")], spacing=8
                                ),
                                on_click=lambda e: cambiar_idioma("es"),
                            ),
                            ft.PopupMenuItem(
                                content=ft.Row(
                                    [ft.Text("🇺🇸"), ft.Text("English")], spacing=8
                                ),
                                on_click=lambda e: cambiar_idioma("en"),
                            ),
                        ],
                    ),
                    ft.Container(height=8),
                ],
            ),
        )