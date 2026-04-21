import flet as ft
from views.layouts.main_layout import MainLayout
from controllers.confirmacion_controller import ConfirmacionController
from core.i18n import I18n, T, BT
from configs.theme import get_colors, Sizes


class ConfirmacionView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = ConfirmacionController()

    def render(self):
        colors = get_colors(self.page)
        ctrl   = self.controller

        # ── Cargar datos ──────────────────────────────────────
        df       = ctrl.cargar_csv()
        csv_path = ctrl.get_csv_path()
        stats    = ctrl.calcular_estadisticas(df) if df is not None else {
            'total': 0, 'buenas': 0, 'malas': 0, 'sin_estrellas': 0}
        tiempos  = ctrl.calcular_tiempos(df) if df is not None else {}

        # ── Gráficas ──────────────────────────────────────────
        pie_b64 = ctrl.generar_pie_chart(
            stats['buenas'], stats['malas'], stats['sin_estrellas']
        ) if df is not None else None

        bar_b64 = ctrl.generar_bar_chart(df) if df is not None else None

        # ── Panel de estadísticas ─────────────────────────────
        def _row(label, value, color=None):
            return ft.Row([
                ft.Text(label, size=Sizes.BODY_SIZE,
                        color=colors["text"], expand=True),
                ft.Text(str(value), size=Sizes.BODY_SIZE,
                        color=color or colors["text"],
                        weight=ft.FontWeight.BOLD),
            ])

        def _badge(color):
            return ft.Container(
                width=14, height=14,
                bgcolor=color,
                border_radius=50,
            )

        panel_stats = ft.Container(
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Text(I18n.t("confirmacion.estadisticas"),
                            size=Sizes.SUBTITLE_SIZE,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_secondary"]),
                    ft.Divider(color=colors["panel_border"]),
                    _row(I18n.t("confirmacion.total"),
                         stats['total']),
                    ft.Row([
                        _badge('#4CAF50'),
                        ft.Text(I18n.t("confirmacion.buenas"),
                                size=Sizes.BODY_SIZE,
                                color=colors["text"], expand=True),
                        ft.Text(str(stats['buenas']),
                                size=Sizes.BODY_SIZE,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.GREEN_700),
                    ]),
                    ft.Row([
                        _badge('#F44336'),
                        ft.Text(I18n.t("confirmacion.malas"),
                                size=Sizes.BODY_SIZE,
                                color=colors["text"], expand=True),
                        ft.Text(str(stats['malas']),
                                size=Sizes.BODY_SIZE,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.RED_700),
                    ]),
                    ft.Row([
                        _badge('#FFC107'),
                        ft.Text(I18n.t("confirmacion.sin_estrellas"),
                                size=Sizes.BODY_SIZE,
                                color=colors["text"], expand=True),
                        ft.Text(str(stats['sin_estrellas']),
                                size=Sizes.BODY_SIZE,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.AMBER_700),
                    ]),
                    ft.Divider(color=colors["panel_border"]),
                    ft.Text(I18n.t("confirmacion.tiempo_obs"),
                            size=Sizes.SUBTITLE_SIZE,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_secondary"]),
                    _row(I18n.t("confirmacion.fecha_inicio"),
                         tiempos.get('global_start', 'N/A')),
                    _row(I18n.t("confirmacion.fecha_fin"),
                         tiempos.get('global_end', 'N/A')),
                    _row(I18n.t("confirmacion.tiempo_total"),
                         tiempos.get('global_total', '0s')),
                    ft.Divider(color=colors["panel_border"]),
                    ft.Text(I18n.t("confirmacion.tiempo_buenas"),
                            size=Sizes.SUBTITLE_SIZE,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_secondary"]),
                    _row(I18n.t("confirmacion.fecha_inicio"),
                         tiempos.get('good_start', 'N/A')),
                    _row(I18n.t("confirmacion.fecha_fin"),
                         tiempos.get('good_end', 'N/A')),
                    _row(I18n.t("confirmacion.tiempo_total"),
                         tiempos.get('good_total', '0s')),
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Contenido de cada tab ─────────────────────────────
        def _grafica_panel(b64, titulo, stats_txt):
            return ft.Column(
                spacing=10,
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Text(titulo,
                            size=Sizes.SUBTITLE_SIZE,
                            weight=ft.FontWeight.BOLD,
                            text_align=ft.TextAlign.CENTER,
                            color=colors["text_secondary"]),
                    ft.Container(
                        content=(
                            ft.Image(
                                src=f"data:image/png;base64,{b64}",
                                fit=ft.BoxFit.CONTAIN,
                            )
                            if b64
                            else ft.Text(
                                I18n.t("confirmacion.sin_datos"),
                                color=colors["text_secondary"],
                                text_align=ft.TextAlign.CENTER)
                        ),
                        height=350,
                        border_radius=10,
                        alignment=ft.Alignment(0, 0),
                        border=ft.Border.all(1, colors["panel_border"]),
                        bgcolor=colors["panel_bg"],
                    ),
                    ft.Text(stats_txt,
                            size=Sizes.CAPTION_SIZE,
                            text_align=ft.TextAlign.CENTER,
                            color=colors["text"]),
                ],
            )

        # ── Tabs manuales (Flet 0.81 no soporta Tab con content) ─
        tab_actual   = [0]

        content_dist  = _grafica_panel(
            pie_b64,
            I18n.t("confirmacion.titulo_pie"),
            ctrl.texto_pie_stats(stats),
        )
        content_tiemp = _grafica_panel(
            bar_b64,
            I18n.t("confirmacion.titulo_barras"),
            ctrl.texto_bar_stats(df),
        )

        vista_dist  = ft.Container(content=content_dist,  visible=True)
        vista_tiemp = ft.Container(content=content_tiemp, visible=False)

        lbl_d = ft.Text(I18n.t("confirmacion.tab_distribucion"),
                        size=13, color=ft.Colors.WHITE,
                        weight=ft.FontWeight.BOLD)
        lbl_t = ft.Text(I18n.t("confirmacion.tab_tiempos"),
                        size=13, color=ft.Colors.BLUE_300)

        btn_d = ft.Container(
            content=lbl_d,
            bgcolor=ft.Colors.BLUE_700,
            border_radius=ft.BorderRadius(
                top_left=8, top_right=0,
                bottom_left=8, bottom_right=0),
            padding=ft.Padding.all(10), width=140,
        )
        btn_t = ft.Container(
            content=lbl_t,
            bgcolor=ft.Colors.BLUE_100,
            border_radius=ft.BorderRadius(
                top_left=0, top_right=8,
                bottom_left=0, bottom_right=8),
            padding=ft.Padding.all(10), width=140,
        )

        def _switch(idx):
            tab_actual[0]    = idx
            vista_dist.visible  = (idx == 0)
            vista_tiemp.visible = (idx == 1)
            btn_d.bgcolor = (ft.Colors.BLUE_700 if idx == 0
                             else ft.Colors.BLUE_100)
            btn_t.bgcolor = (ft.Colors.BLUE_700 if idx == 1
                             else ft.Colors.BLUE_100)
            lbl_d.color = (ft.Colors.WHITE  if idx == 0
                           else ft.Colors.BLUE_300)
            lbl_t.color = (ft.Colors.WHITE  if idx == 1
                           else ft.Colors.BLUE_300)
            lbl_d.weight = (ft.FontWeight.BOLD   if idx == 0
                            else ft.FontWeight.NORMAL)
            lbl_t.weight = (ft.FontWeight.BOLD   if idx == 1
                            else ft.FontWeight.NORMAL)
            self.page.update()

        btn_d.on_click = lambda e: _switch(0)
        btn_t.on_click = lambda e: _switch(1)

        panel_graficas = ft.Container(
            content=ft.Column(
                spacing=0,
                controls=[
                    ft.Row([btn_d, btn_t], spacing=0),
                    ft.Container(
                        content=ft.Stack(
                            controls=[vista_dist, vista_tiemp],
                        ),
                        padding=ft.Padding.all(10),
                    ),
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Botón continuar ───────────────────────────────────
        btn_continuar = ft.FilledButton(
            I18n.t("confirmacion.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            on_click=lambda e: self.router.navigate("/cabecera"),
        )
        BT.register(btn_continuar, "confirmacion.continuar")

        # ── Info CSV ──────────────────────────────────────────
        import os as _os
        csv_info = ft.Text(
            f"{I18n.t('confirmacion.csv_cargado')}"
            f"{_os.path.basename(csv_path)}"
            if csv_path
            else I18n.t("confirmacion.sin_csv"),
            size=Sizes.BODY_SIZE,
            color=colors["text_secondary"],
            text_align=ft.TextAlign.CENTER,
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
                        spacing=10,
                        controls=[
                            T("confirmacion.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_LARGE,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),

                            ft.Container(height=4),
                            csv_info,
                            ft.Container(height=8),

                            # Panel principal — stats + graficas lado a lado
                            ft.Row(
                                expand=True,
                                spacing=16,
                                controls=[
                                    panel_stats,
                                    panel_graficas,
                                ],
                            ),

                            ft.Container(height=8),
                            ft.Row(
                                alignment=ft.MainAxisAlignment.END,
                                controls=[btn_continuar],
                            ),
                        ],
                    ),
                    padding=ft.Padding.all(Sizes.PAGE_PADDING),
                    border_radius=Sizes.CARD_RADIUS,
                    bgcolor=colors["background"],
                    shadow=ft.BoxShadow(
                        spread_radius=1,
                        blur_radius=15,
                        color=ft.Colors.with_opacity(
                            0.25, ft.Colors.BLACK),
                        offset=ft.Offset(0, 4),
                    ),
                ),
            ],
        )

        return MainLayout(page=self.page, content=content, router=self.router)