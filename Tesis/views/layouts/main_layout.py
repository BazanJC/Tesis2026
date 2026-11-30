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
        current_route = next(
            (route for route in ROUTES if route["path"] == self._ruta_actual),
            {},
        )
        selected_path = current_route.get("nav_parent", self._ruta_actual)
        selected = paths.index(selected_path) if selected_path in paths else 0

        destinations = [
            ft.NavigationRailDestination(
                icon=r["icon"],
                selected_icon=r.get("selected_icon", r["icon"]),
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

        leading_controls = [
            ft.Container(height=16),
            ft.Icon(ft.Icons.STARS, color=colors["icon_color"], size=36),
            ft.Text(
                I18n.t("app.name"),
                size=11,
                weight=ft.FontWeight.BOLD,
                color=colors["text_primary"],
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Container(height=8),
        ]
        workflow_key = current_route.get("workflow")
        if workflow_key:
            step = current_route["workflow_step"]
            total = current_route["workflow_total"]
            leading_controls.extend(
                [
                    ft.Container(
                        width=210,
                        padding=10,
                        border_radius=10,
                        bgcolor=colors["panel_bg"],
                        border=ft.Border.all(1, colors["panel_border"]),
                        content=ft.Column(
                            spacing=6,
                            controls=[
                                ft.Text(
                                    I18n.t("nav.workflow"),
                                    size=10,
                                    weight=ft.FontWeight.BOLD,
                                    color=colors["text_secondary"],
                                ),
                                ft.Text(
                                    I18n.t(workflow_key),
                                    size=12,
                                    weight=ft.FontWeight.W_600,
                                    color=colors["text_primary"],
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.ProgressBar(
                                    value=step / total,
                                    color=colors["primary"],
                                    bgcolor=colors["panel_border"],
                                    height=4,
                                ),
                                ft.Text(
                                    I18n.t("nav.step").format(
                                        current=step,
                                        total=total,
                                    ),
                                    size=10,
                                    color=colors["text_secondary"],
                                ),
                            ],
                        ),
                    ),
                    ft.Container(height=8),
                ]
            )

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
                controls=leading_controls,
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