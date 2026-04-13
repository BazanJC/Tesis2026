import flet as ft
import os
from views.layouts.main_layout import MainLayout
from controllers.seleccion_controller import SeleccionController
from core.i18n import I18n, T, BT
from core.state import AppState
from configs.theme import get_colors, Sizes

class SeleccionView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = SeleccionController()

    def render(self):
        colors = get_colors(self.page)

        carpeta_actual = self.controller.get_carpeta()
        fits_count     = self.controller.contar_fits(carpeta_actual)

        # ── Textos de estado ──────────────────────────────────
        txt_carpeta = ft.Text(
            f"{I18n.t('seleccion.carpeta_ok')}{carpeta_actual}"
            if carpeta_actual
            else I18n.t("seleccion.sin_carpeta"),
            size=Sizes.BODY_SIZE,
            text_align=ft.TextAlign.CENTER,
            color=colors["text_secondary"],
        )

        txt_fits = ft.Text(
            f"{I18n.t('seleccion.fits_count').split(':')[0]}: {fits_count}"
            if carpeta_actual
            else I18n.t("seleccion.fits_count"),
            size=Sizes.BODY_SIZE,
            text_align=ft.TextAlign.CENTER,
            color=ft.Colors.GREEN if fits_count > 0 else colors["text_secondary"],
        )

        btn_continuar = ft.FilledButton(
            I18n.t("seleccion.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            disabled=fits_count == 0,
            on_click=lambda e: self.router.navigate("/clasificacion"),
        )
        BT.register(btn_continuar, "seleccion.continuar")

        # ── Callback on_result ────────────────────────────────
        async def abrir_carpeta(e):
            # ✅ Patrón oficial Flet 0.81 — sin overlay, sin page.update()
            carpeta = await ft.FilePicker().get_directory_path()

            if not carpeta:
                return

            self.controller.set_carpeta(carpeta)
            count = self.controller.contar_fits(carpeta)

            txt_carpeta.value = f"{I18n.t('seleccion.carpeta_ok')}{carpeta}"
            txt_carpeta.color = colors["text_secondary"]

            if count > 0:
                txt_fits.value         = f"{I18n.t('seleccion.fits_count').split(':')[0]}: {count}"
                txt_fits.color         = ft.Colors.GREEN
                btn_continuar.disabled = False
            else:
                txt_fits.value         = I18n.t("seleccion.sin_fits")
                txt_fits.color         = ft.Colors.RED
                btn_continuar.disabled = True

            self.page.update()

        btn_seleccionar = ft.FilledTonalButton(
            I18n.t("seleccion.seleccionar"),
            icon=ft.Icons.FOLDER_OPEN,
            on_click=abrir_carpeta,
        )
        BT.register(btn_seleccionar, "seleccion.seleccionar")

        # ── Paneles ───────────────────────────────────────────
        panel_instrucciones = ft.Container(
            content=ft.Column(
                spacing=5,
                controls=[
                    ft.Text(
                        I18n.t("seleccion.instrucciones"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"],
                    ),
                    ft.Divider(color=colors["panel_border"]),
                    ft.Text(
                        I18n.t("seleccion.instrucciones_texto"),
                        size=Sizes.BODY_SIZE,
                        text_align=ft.TextAlign.START,
                        selectable=True,
                        color=colors["text"],
                    ),
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        panel_estado = ft.Container(
            content=ft.Column(
                spacing=5,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        I18n.t("seleccion.estado"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"],
                    ),
                    ft.Divider(color=colors["panel_border"]),
                    txt_carpeta,
                    txt_fits,
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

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
                            T("seleccion.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_LARGE,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),
                            ft.Container(height=10),
                            T("seleccion.subtitulo",
                              text_align=ft.TextAlign.CENTER,
                              size=Sizes.BODY_SIZE,
                              color=colors["text_secondary"]),
                            ft.Container(height=20),
                            panel_instrucciones,
                            panel_estado,
                            ft.Container(height=20),
                            ft.Row(
                                alignment=ft.MainAxisAlignment.CENTER,
                                spacing=20,
                                controls=[btn_seleccionar, btn_continuar],
                            ),
                        ],
                    ),
                    padding=ft.Padding.all(Sizes.PAGE_PADDING),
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
