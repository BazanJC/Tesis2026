import flet as ft
from views.layouts.main_layout import MainLayout
from controllers.bienvenida_controller import BienvenidaController
from core.i18n import I18n, T, BT
from configs.theme import get_colors, Sizes

class BienvenidaView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = BienvenidaController()

    def render(self):
        colors = get_colors(self.page)

        # ── Botón siguiente ───────────────────────────────────
        btn_siguiente = ft.FilledButton(
            I18n.t("bienvenida.siguiente"),
            icon=ft.Icons.EXPLORE_OUTLINED,
            on_click=lambda e: self.router.navigate("/seleccion"),
        )
        BT.register(btn_siguiente, "bienvenida.siguiente")

        # ── Panel de descripción ──────────────────────────────
        descripcion_panel = ft.Container(
            content=ft.Column(
                spacing=10,
                controls=[
                    ft.Text(
                        I18n.t("bienvenida.acerca"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"],
                    ),
                    ft.Divider(color=colors["panel_border"]),
                    ft.Text(
                        I18n.t("bienvenida.descripcion"),
                        size=Sizes.BODY_SIZE,
                        text_align=ft.TextAlign.START,
                        selectable=True,
                        color=colors["text"],
                    ),
                ],
            ),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            padding=ft.Padding.all(Sizes.CARD_PADDING),  # ← CARD_PADDING aquí
        )

        # ── Contenido principal ───────────────────────────────
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.START,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        alignment=ft.MainAxisAlignment.START,
                        spacing=15,
                        controls=[
                            T("bienvenida.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_LARGE,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),

                            ft.Container(height=10),

                            T("bienvenida.subtitulo",
                              text_align=ft.TextAlign.CENTER,
                              size=Sizes.BODY_SIZE,
                              color=colors["text_secondary"]),

                            ft.Container(height=20),

                            ft.Container(
                                content=descripcion_panel,
                                expand=True,
                            ),

                            ft.Container(height=20),

                            ft.Row(
                                alignment=ft.MainAxisAlignment.CENTER,
                                controls=[btn_siguiente],
                            ),
                        ],
                    ),
                    padding=ft.Padding.all(Sizes.PAGE_PADDING),  # ← corregido
                    border_radius=Sizes.CARD_RADIUS,
                    bgcolor=colors["background"],
                    shadow=ft.BoxShadow(
                        spread_radius=1,
                        blur_radius=15,
                        color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK),
                        offset=ft.Offset(0, 4),
                    ),
                ),
            ],
        )

        return MainLayout(page=self.page, content=content, router=self.router)