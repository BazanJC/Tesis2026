import flet as ft
import os
import pandas as pd
from views.layouts.main_layout import MainLayout
from views.components.fits_viewer import FitsViewer
from controllers.validacion_controller import ValidacionController
from services.fits_processor import FitsProcessor
from core.i18n import I18n, T, BT
from configs.theme import get_colors, Sizes

class ValidacionView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = ValidacionController()
        self.processor  = FitsProcessor()

        # Estado interno
        self._df              = None   # DataFrame del CSV
        self._categorias      = {}     # {filename: categoria}
        self._selected_image  = None
        self._image_list_ref  = None   # referencia al ListView

        # FitsViewer — se crea una vez
        self._viewer = FitsViewer(
            page=self.page,
            fits_processor=self.processor,
            on_image_selected=self._on_image_selected,
            on_category_changed=self._on_category_changed,
        )

        # Cargar datos
        self._cargar_datos()
        

    def _cargar_datos(self):
        carpeta = self.controller.get_carpeta()
        if carpeta:
            self._viewer.set_folder_path(carpeta)

        df = self.controller.cargar_csv()
        if df is not None:
            self._df = df
            self._categorias = {
                row['archivo']: row['categoria']
                for _, row in df.iterrows()
            }

    def _on_image_selected(self, path: str):
        self._selected_image = path
        if self._btn_continuar:
            self._btn_continuar.disabled = False
        try:
            self.page.update()
        except Exception:
            pass

    def _on_category_changed(self, filename: str, new_cat: str):
        self._categorias[filename] = new_cat

        if self._df is not None:
            mask = self._df['archivo'] == filename
            if mask.any():
                self._df.loc[mask, 'categoria'] = new_cat
                self.controller.guardar_csv(self._df)

        self._rebuild_list()

        self.page.snack_bar = ft.SnackBar(
            content=ft.Text(
                f"{I18n.t('validacion.cat_actualizada')}"
                f"{filename} → {new_cat}"
            ),
            open=True,
        )
        try:
            self.page.update()
        except Exception:
            pass

    def _get_cat_color(self, cat: str):
        c = (cat or "").lower()
        if c == "buenas":              return ft.Colors.GREEN_700
        if c in ("malas", "borrosas"): return ft.Colors.RED_700
        if c == "sin_estrellas":       return ft.Colors.AMBER_700
        return ft.Colors.GREY_700

    def _rebuild_list(self):
        """Reconstruye el ListView con las categorías actuales."""
        if self._image_list_ref is None:
            return
        self._image_list_ref.controls.clear()

        if self._df is None or self._df.empty:
            self._image_list_ref.controls.append(
                ft.Text(I18n.t("validacion.sin_resultados"),
                        italic=True, color=ft.Colors.GREY_600)
            )
            try:
                self.page.update()
            except Exception:
                pass
            return

        for _, row in self._df.iterrows():
            fname = row['archivo']
            cat   = self._categorias.get(fname, row.get('categoria', ''))
            color = self._get_cat_color(cat)

            btn = ft.TextButton(
                content=ft.Row([
                    ft.Icon(ft.Icons.IMAGE, color=ft.Colors.WHITE, size=18),
                    ft.Text(fname, color=ft.Colors.WHITE, size=13,
                            weight=ft.FontWeight.BOLD,
                            overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"— {cat}", color=ft.Colors.WHITE, size=13),
                ], spacing=8),
                style=ft.ButtonStyle(
                    bgcolor=color,
                    color=ft.Colors.WHITE,
                    shape=ft.RoundedRectangleBorder(radius=8),
                    padding=ft.Padding.all(12),
                ),
                expand=True,
                height=48,
                on_click=lambda e, f=fname: self._viewer.show_file_details(
                    f, category=self._categorias.get(f, "")
                ),
            )
            self._image_list_ref.controls.append(btn)

        try:
            self.page.update()
        except Exception:
            pass

    def render(self):
        colors = get_colors(self.page)
        carpeta = self.controller.get_carpeta()
        csv_path = self.controller.get_csv_path()

        # ── Botón continuar ───────────────────────────────────
        self._btn_continuar = ft.FilledButton(
            I18n.t("validacion.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            disabled=self._selected_image is None,
            on_click=lambda e: self.router.navigate("/confirmacion"),
        )
        BT.register(self._btn_continuar, "validacion.continuar")

        # ── ListView ──────────────────────────────────────────
        self._image_list_ref = ft.ListView(
            expand=True,
            spacing=6,
            padding=ft.Padding.all(8),
        )
        self._rebuild_list()

        # ── Leyenda ───────────────────────────────────────────
        def _badge(label, color):
            return ft.Container(
                content=ft.Text(label, color=ft.Colors.WHITE,
                                text_align=ft.TextAlign.CENTER,
                                size=13),
                bgcolor=color,
                border_radius=8,
                padding=ft.Padding.all(10),
                width=130,
            )

        leyenda = ft.Row(
            [
                _badge(I18n.t("validacion.buenas"),        ft.Colors.GREEN_700),
                _badge(I18n.t("validacion.malas"),         ft.Colors.RED_700),
                _badge(I18n.t("validacion.sin_estrellas"), ft.Colors.AMBER_700),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=14,
        )

        # ── Panel instrucciones ───────────────────────────────
        panel_instrucciones = ft.Container(
            content=ft.Column(spacing=5, controls=[
                ft.Text(I18n.t("validacion.instrucciones"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"]),
                ft.Divider(color=colors["panel_border"]),
                ft.Text(I18n.t("validacion.instrucciones_texto"),
                        size=Sizes.BODY_SIZE,
                        selectable=True,
                        color=colors["text"]),
            ]),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Panel leyenda ─────────────────────────────────────
        panel_leyenda = ft.Container(
            content=ft.Column(spacing=10, controls=[
                ft.Text(I18n.t("validacion.leyenda"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"]),
                ft.Divider(color=colors["panel_border"]),
                leyenda,
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Panel lista ───────────────────────────────────────
        panel_lista = ft.Container(
            content=ft.Column(spacing=8, controls=[
                ft.Text(I18n.t("validacion.listado"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"]),
                ft.Divider(color=colors["panel_border"]),
                ft.Container(
                    content=self._image_list_ref,
                    expand=True,
                    border_radius=8,
                    bgcolor=colors["panel_bg"],
                    border=ft.Border.all(1, colors["panel_border"]),
                    padding=ft.Padding.all(8),
                ),
            ], expand=True),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            height=420,
            expand=True,
        )

        # ── Layout principal ──────────────────────────────────
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=15,
                        controls=[
                            T("validacion.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_LARGE,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),

                            ft.Container(height=8),

                            # Info CSV y carpeta
                            ft.Text(
                                f"{I18n.t('validacion.dir_actual')}{carpeta}"
                                if carpeta
                                else I18n.t("validacion.sin_dir"),
                                size=Sizes.BODY_SIZE,
                                color=colors["text_secondary"],
                                text_align=ft.TextAlign.CENTER,
                            ),
                            ft.Text(
                                f"{I18n.t('validacion.csv_cargado')}"
                                f"{os.path.basename(csv_path)}"
                                if csv_path
                                else I18n.t("validacion.sin_csv"),
                                size=Sizes.BODY_SIZE,
                                color=colors["text_secondary"],
                                text_align=ft.TextAlign.CENTER,
                            ),

                            ft.Container(height=8),
                            panel_instrucciones,
                            panel_leyenda,
                            panel_lista,
                            ft.Container(height=8),

                            ft.Row(
                                alignment=ft.MainAxisAlignment.CENTER,
                                controls=[self._btn_continuar],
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