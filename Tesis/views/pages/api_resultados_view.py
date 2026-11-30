import flet as ft
import os
from views.layouts.main_layout import MainLayout
from controllers.api_resultados_controller import ApiResultadosController
from services.star_map_service import StarMapService
from core.i18n import I18n, T, BT
from core import ui_helpers
from configs.theme import get_colors, Sizes


class ApiResultadosView:
    def __init__(self, page, router):
        self.page = page
        self.router = router
        self.controller = ApiResultadosController()
        self._df = None
        self._archivo = None
        self._mapa_dialog = None
        self._generating_map = False
        self._loop = None  # Para almacenar el event loop
        self._enrich_star_names = None

        # Cargar datos
        self.controller.setup_dirs()
        self._df = self.controller.cargar_calibracion()
        self._fits = self.controller.cargar_fits_files()
        if self._df is not None and not self._df.empty \
                and 'Archivo_FITS' in self._df.columns:
            self._archivo = self._df['Archivo_FITS'].iloc[0]

    # ── Helpers ───────────────────────────────────────────────
    def _snack(self, msg: str, color=None):
        ui_helpers.show_snack(self.page, msg, bgcolor=color or ft.Colors.BLUE_700)

    def _init_dialog(self):
        if self._mapa_dialog is None:
            self._mapa_dialog = ft.AlertDialog(
                modal=True,
                shape=ft.RoundedRectangleBorder(radius=14),
                actions_alignment=ft.MainAxisAlignment.END,
            )

    def _open_mapa(self):
        self._init_dialog()
        ui_helpers.open_dialog(self.page, self._mapa_dialog)

    def _close_mapa(self, e=None):
        if self._mapa_dialog:
            ui_helpers.pop_dialog(self.page, self._mapa_dialog)

    # ── Tarjeta de calibración ────────────────────────────────
    def _cal_card(self, label: str, value: str, colors: dict) -> ft.Container:
        return ft.Container(
            content=ft.Column([
                ft.Text(label, size=12, color=colors["text_secondary"]),
                ft.Text(value, size=15, weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
            ], spacing=4),
            padding=ft.Padding.all(14),
            border_radius=10,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

    # ── Mapa estelar optimizado ───────────────────────────────
    def _show_mapa(self, e, colors: dict):
        if self._generating_map:
            self._snack(I18n.t("api_resultados.mapa_ya_generando"),
                        ft.Colors.AMBER_700)
            return

        if self._df is None or self._archivo is None:
            self._snack(I18n.t("api_resultados.sin_datos"),
                        ft.Colors.AMBER_700)
            return

        coords = self.controller.get_coords(
            self._df, self._archivo)
        if coords is None:
            self._snack(I18n.t("api_resultados.sin_calibracion"),
                        ft.Colors.AMBER_700)
            return

        ra_c, dec_c, radio = coords
        enriquecer_nombres = bool(
            self._enrich_star_names and self._enrich_star_names.value
        )
        coordenadas_locales, error_local = (
            self.controller.cargar_coordenadas_locales())
        self._generating_map = True
        self._init_dialog()

        # ── Spinner ───────────────────────────────────────────
        loading = ft.Column([
            ft.ProgressRing(width=50, height=50,
                            color=colors["button_bg"]),
            ft.Text(I18n.t("api_resultados.mapa_generando"),
                    size=14, color=colors["text_primary"]),
            ft.Text(I18n.t("api_resultados.catalogo_local"),
                    size=11, color=colors["text_secondary"]),
            *(
                [ft.Text(I18n.t("api_resultados.vizier_consultando"),
                         size=11, color=colors["text_secondary"])]
                if enriquecer_nombres else []
            ),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=10)

        img_container = ft.Container(
            width=900, height=600,
            content=loading,
            bgcolor=colors["background"],
            border_radius=12,
            border=ft.Border.all(1, colors["panel_border"]),
            alignment=ft.Alignment(0, 0),
        )

        self._mapa_dialog.title = ft.Row([
            ft.Icon(ft.Icons.STAR_RATE,
                    color=ft.Colors.AMBER_400, size=24),
            ft.Text(I18n.t("api_resultados.mapa_estelar"), size=18,
                    weight=ft.FontWeight.BOLD,
                    color=colors["text_primary"]),
        ], spacing=10)

        self._mapa_dialog.content = ft.Container(
            content=ft.Column([
                ft.Text(
                    I18n.t("api_resultados.centro_mapa").format(
                        ra=ra_c, dec=dec_c, radius=radio
                    ),
                    size=11, color=colors["text_secondary"],
                    text_align=ft.TextAlign.CENTER),
                ft.Container(height=5),
                img_container,
            ], spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.all(15),
            width=980,
            bgcolor=colors["background"],
        )

        self._mapa_dialog.actions = [
            ft.TextButton(
                I18n.t("api_resultados.cerrar"), on_click=self._close_mapa,
                style=ft.ButtonStyle(color=colors["button_bg"])),
        ]

        self._open_mapa()

        # ── Genera en hilo via page.run_thread ────────────────
        # page.run_thread() usa el executor de Flet — garantiza
        # que page.update() refresca la ventana correctamente
        def _generate():
            try:
                b64, msg = StarMapService.generar(
                    ra_c, dec_c, radio, coordenadas_locales,
                    enriquecer_nombres=enriquecer_nombres)
                if not b64 and error_local:
                    msg = f"{msg}\n{error_local}"
            except Exception as ex:
                b64, msg = None, str(ex)

            # Actualiza UI — estamos dentro del executor de Flet
            if b64:
                img_container.content = ft.InteractiveViewer(
                    content=ft.Image(
                        src=f"data:image/png;base64,{b64}",
                        width=880, height=580,
                        fit=ft.BoxFit.CONTAIN,
                    ),
                    min_scale=0.3, max_scale=5.0,
                    scale=1.0,
                    boundary_margin=ft.Margin.all(20),
                    constrained=False,
                )
                es_respaldo_local = msg.startswith("Mapa local generado")
                hay_aviso = "Aviso:" in msg
                ui_helpers.show_snack(
                    self.page,
                    f"{'⚠️' if es_respaldo_local or hay_aviso else '✅'} {msg}",
                    bgcolor=(
                        ft.Colors.AMBER_800
                        if es_respaldo_local or hay_aviso
                        else ft.Colors.GREEN_700
                    ),
                )
            else:
                img_container.content = ft.Column([
                    ft.Icon(ft.Icons.ERROR_OUTLINE,
                            color=ft.Colors.RED_400, size=40),
                    ft.Text(I18n.t("api_resultados.error_mapa"),
                            color=ft.Colors.RED_400, size=14),
                    ft.Text(msg, size=11,
                            color=colors["text_secondary"],
                            text_align=ft.TextAlign.CENTER),
                    ft.FilledButton(
                        I18n.t("api_resultados.reintentar_mapa"),
                        icon=ft.Icons.REFRESH,
                        on_click=lambda e: self._show_mapa(
                            e, colors)),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                alignment=ft.MainAxisAlignment.CENTER)
                ui_helpers.show_snack(
                    self.page, f"❌ {msg}", bgcolor=ft.Colors.RED_700,
                )

            self._generating_map = False
            img_container.update()
            self.page.update()

        # ✅ page.run_thread — executor de Flet, no threading.Thread
        self.page.run_thread(_generate)
    
    # ── Panel de calibración ──────────────────────────────────
    def _build_calibration_panel(self, colors, ctrl):
        campos = {
            'RA_decimal': I18n.t("api_resultados.ra_decimal"),
            'DEC_decimal': I18n.t("api_resultados.dec_decimal"),
            'RA_hms': I18n.t("api_resultados.ra_hms"),
            'DEC_dms': I18n.t("api_resultados.dec_dms"),
            'Radio_grados': I18n.t("api_resultados.radio"),
            'Orientacion_grados': I18n.t("api_resultados.orientacion"),
            'Escala_pixel_arcsec': I18n.t("api_resultados.escala"),
        }

        cal_controls = ft.Column(spacing=10, expand=True)

        def rebuild():
            cal_controls.controls.clear()
            cal = ctrl.get_calibracion_para(self._df, self._archivo)
            if cal is None:
                cal_controls.controls.append(
                    ft.Text(I18n.t("api_resultados.sin_datos"), color=colors["text_secondary"], italic=True)
                )
                return

            filas = []
            for key, label in campos.items():
                if key not in cal:
                    continue
                val = cal[key]
                val_str = f"{val:.4f}" if isinstance(val, float) else str(val)
                filas.append(self._cal_card(label, val_str, colors))
                if len(filas) == 2:
                    cal_controls.controls.append(ft.Row(filas[:], spacing=10, expand=True))
                    filas.clear()
            if filas:
                cal_controls.controls.append(ft.Row(filas[:], spacing=10, expand=True))

        rebuild()
        self._rebuild_cal = rebuild

        return ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.AUTO_GRAPH, color=ft.Colors.WHITE),
                        ft.Text(I18n.t("api_resultados.calibracion"), color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD),
                    ], spacing=8),
                    padding=ft.Padding(left=14, top=8, right=14, bottom=8),
                    bgcolor=colors["button_bg"],
                    border_radius=ft.BorderRadius(top_left=8, top_right=8, bottom_left=0, bottom_right=0),
                ),
                ft.Container(content=cal_controls, padding=ft.Padding.all(14), bgcolor=colors["background"]),
            ], spacing=0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
            expand=True,
        )

    # ── Lista de archivos FITS ────────────────────────────────
    def _build_fits_list(self, colors, ctrl):
        fits_lv = ft.ListView(spacing=2, height=180, padding=ft.Padding.all(8))

        def rebuild():
            fits_lv.controls.clear()
            if not self._fits:
                fits_lv.controls.append(
                    ft.Text(I18n.t("api_resultados.sin_fits"), color=colors["text_secondary"], italic=True)
                )
                return

            for fp in self._fits:
                fn = os.path.basename(fp)
                size = os.path.getsize(fp) / 1024
                sel = fn == self._archivo

                # Tipo de archivo
                file_type = "📁 FITS"
                if "wcs" in fn.lower():
                    file_type = "🌐 WCS"
                elif "new-image" in fn.lower():
                    file_type = "🖼️ Imagen"
                elif "rdls" in fn.lower():
                    file_type = "⭐ Estrellas"
                elif "corr" in fn.lower():
                    file_type = "📊 Corrección"

                def select(f=fn):
                    self._archivo = f
                    rebuild()
                    if hasattr(self, '_rebuild_cal'):
                        self._rebuild_cal()
                    fits_lv.update()
                    if hasattr(self, '_cal_controls'):
                        self._cal_controls.update()

                fits_lv.controls.append(
                    ft.GestureDetector(
                        content=ft.Container(
                            content=ft.Row([
                                ft.Icon(ft.Icons.INSERT_DRIVE_FILE,
                                        color=ft.Colors.BLUE_400 if sel else colors["text_secondary"], size=20),
                                ft.Column([
                                    ft.Text(fn, size=13, weight=ft.FontWeight.BOLD if sel else ft.FontWeight.NORMAL,
                                           color=colors["text_primary"] if sel else colors["text"]),
                                    ft.Text(f"{file_type} • {size:.1f} KB", size=10, color=colors["text_secondary"]),
                                ], spacing=2, expand=True),
                            ], spacing=10, alignment=ft.MainAxisAlignment.START),
                            padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                            border_radius=8,
                            bgcolor=ft.Colors.with_opacity(0.1, colors["button_bg"]) if sel else None,
                        ),
                        on_tap=lambda e, f=fn: select(f),
                    )
                )

        rebuild()
        self._rebuild_fits = rebuild

        return ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.FOLDER_OPEN, color=ft.Colors.WHITE),
                        ft.Text(I18n.t("api_resultados.archivos_fits"), color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD),
                    ], spacing=8),
                    padding=ft.Padding(left=14, top=8, right=14, bottom=8),
                    bgcolor=colors["button_bg"],
                    border_radius=ft.BorderRadius(top_left=8, top_right=8, bottom_left=0, bottom_right=0),
                ),
                ft.Container(content=fits_lv, padding=ft.Padding.all(8), bgcolor=colors["background"]),
            ], spacing=0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
        )

    # ── Render principal ──────────────────────────────────────
    def render(self):
        colors = get_colors(self.page)
        ctrl = self.controller

        # Botones
        def actualizar(e):
            self._df = ctrl.cargar_calibracion()
            self._fits = ctrl.cargar_fits_files()
            if self._df is not None and 'Archivo_FITS' in self._df.columns:
                self._archivo = self._df['Archivo_FITS'].iloc[0]
            if hasattr(self, '_rebuild_fits'):
                self._rebuild_fits()
            if hasattr(self, '_rebuild_cal'):
                self._rebuild_cal()

        btn_actualizar = ft.FilledTonalButton(
            I18n.t("api_resultados.actualizar"), icon=ft.Icons.REFRESH, on_click=actualizar
        )
        self._enrich_star_names = ft.Checkbox(
            label=I18n.t("api_resultados.vizier_opcional"),
            value=False,
            tooltip=I18n.t("api_resultados.vizier_tooltip"),
        )
        btn_mapa = ft.FilledButton(
            I18n.t("api_resultados.mapa_estelar"), icon=ft.Icons.MAP,
            on_click=lambda e: self._show_mapa(e, colors)
        )
        btn_continuar = ft.FilledButton(
            I18n.t("api_resultados.continuar"), icon=ft.Icons.ARROW_FORWARD,
            on_click=lambda e: self.router.navigate("/api_mapas")
        )

        BT.register(btn_actualizar, "api_resultados.actualizar")
        BT.register(btn_mapa, "api_resultados.mapa_estelar")
        BT.register(btn_continuar, "api_resultados.continuar")

        # Paneles
        cal_panel = self._build_calibration_panel(colors, ctrl)
        fits_panel = self._build_fits_list(colors, ctrl)

        # Layout principal
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        spacing=12,
                        expand=True,
                        controls=[
                            T("api_resultados.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_MEDIUM,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),
                            ft.Container(height=4),
                            ft.Row([btn_actualizar, btn_mapa, self._enrich_star_names],
                                   spacing=12, wrap=True),
                            cal_panel,
                            fits_panel,
                            ft.Row(alignment=ft.MainAxisAlignment.END, controls=[btn_continuar]),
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