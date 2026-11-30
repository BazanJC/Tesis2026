import flet as ft
import os
import pandas as pd
from views.layouts.main_layout import MainLayout
from controllers.api_mapas_controller import ApiMapasController
from core.i18n import I18n, T, BT
from core import ui_helpers
from configs.theme import get_colors, Sizes


class ApiMapasView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = ApiMapasController()
        self._sel: dict = {}
        self._rebuild_tabla = None

        # ✅ AlertDialog con contenido mínimo obligatorio
        # Flet 0.81 lanza ValueError si está vacío en overlay
        self._confirm_dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=12),
            actions_alignment=ft.MainAxisAlignment.END,
            title=ft.Text(""),
            content=ft.Text(""),
            actions=[
                ft.TextButton(
                    "OK",
                    on_click=lambda e: self._close_dialog()),
            ],
        )
        # Flet 1.x: dialogs vía page.show_dialog, no page.overlay

        self.controller.setup_dirs()

    # ── Dialog ────────────────────────────────────────────────
    def _open_dialog(self):
        ui_helpers.open_dialog(self.page, self._confirm_dialog)

    def _close_dialog(self, e=None):
        ui_helpers.pop_dialog(self.page, self._confirm_dialog)

    # ── Snackbar ──────────────────────────────────────────────
    def _snack(self, msg: str, color=None):
        ui_helpers.show_snack(self.page, msg, bgcolor=color or ft.Colors.BLUE_700)

    # ── Tarjeta estadística ───────────────────────────────────
    def _stat_card(self, label: str, value: str,
                   icon, color,
                   colors: dict) -> ft.Container:
        return ft.Container(
            content=ft.Column([
                ft.Icon(icon, color=color, size=28),
                ft.Text(value, size=20,
                        weight=ft.FontWeight.BOLD,
                        color=colors["text_primary"],
                        text_align=ft.TextAlign.CENTER),
                ft.Text(label, size=11,
                        color=colors["text_secondary"],
                        text_align=ft.TextAlign.CENTER),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               spacing=6),
            padding=ft.Padding.all(16),
            border_radius=12,
            bgcolor=ft.Colors.with_opacity(0.08, color),
            border=ft.Border.all(
                1, ft.Colors.with_opacity(0.3, color)),
            expand=True,
        )

    # ── Panel resumen ─────────────────────────────────────────
    def _build_resumen(self, colors: dict) -> ft.Container:
        res   = self.controller.get_resumen_fotometrico()
        sup   = self.controller.get_resumen_superposiciones()

        n_total = res.get('estrellas_procesadas', 0)
        n_super = sup.get('total', 0)
        n_pos   = res.get('flujos_positivos', 0)
        snr     = (res.get('estadisticas', {})
                      .get('snr', {})
                      .get('promedio', 0.0))
        params  = res.get('parametros_apertura', {})
        fwhm    = params.get('fwhm_estimado', 0.0)
        r_ap    = params.get('radio_estrella', 0.0)
        r_in    = params.get('radio_fondo_interno', 0.0)
        r_out   = params.get('radio_fondo_externo', 0.0)

        cards = ft.Row([
            self._stat_card(
                I18n.t("api_mapas.estrellas_total"), str(n_total),
                ft.Icons.STAR,
                ft.Colors.AMBER_400, colors),
            self._stat_card(
                I18n.t("api_mapas.superposiciones"), str(n_super),
                ft.Icons.WARNING_ROUNDED,
                ft.Colors.ORANGE_400, colors),
            self._stat_card(
                I18n.t("api_mapas.flujos_positivos"), str(n_pos),
                ft.Icons.TRENDING_UP,
                ft.Colors.GREEN_400, colors),
            self._stat_card(
                I18n.t("api_mapas.snr_promedio"), f"{snr:.1f}",
                ft.Icons.SIGNAL_CELLULAR_ALT,
                ft.Colors.BLUE_400, colors),
        ], spacing=12, expand=True)

        def _param(label, val):
            return ft.Container(
                content=ft.Column([
                    ft.Text(label, size=11,
                            color=colors["text_secondary"]),
                    ft.Text(val, size=14,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"]),
                ], spacing=3),
                expand=True,
                padding=ft.Padding.all(10),
                border_radius=8,
                bgcolor=colors["panel_bg"],
                border=ft.Border.all(
                    1, colors["panel_border"]),
            )

        params_row = ft.Row([
            _param("FWHM",         f"{fwhm:.2f} px"),
            _param(I18n.t("api_mapas.radio_apertura"), f"{r_ap:.2f} px"),
            _param(I18n.t("api_mapas.anillo_fondo"),
                   f"{r_in:.2f}–{r_out:.2f} px"),
        ], spacing=10)

        return ft.Container(
            content=ft.Column(
                [cards, params_row], spacing=12),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["background"],
            border=ft.Border.all(1, colors["panel_border"]),
        )

    # ── Generar gráfico en hilo ───────────────────────────────
    def _regen_grafico(self, img_area: ft.Container,
                       colors: dict):
        image_b64 = self.controller.generar_grafico()

        if image_b64:
            img_area.content = ft.InteractiveViewer(
                content=ft.Image(
                    src=f"data:image/png;base64,{image_b64}",
                    width=780, height=560,
                    fit=ft.BoxFit.CONTAIN),
                min_scale=0.3, max_scale=5.0,
                scale=1.0,
                boundary_margin=ft.Margin.all(10),
                constrained=False,
            )
        else:
            img_area.content = ft.Column([
                ft.Icon(ft.Icons.IMAGE_NOT_SUPPORTED,
                        color=ft.Colors.RED_400, size=40),
                ft.Text(I18n.t("api_mapas.error"),
                        color=ft.Colors.RED_400),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               alignment=ft.MainAxisAlignment.CENTER)
        try:
            img_area.update()
            self.page.update()
        except Exception:
            pass

    # ── Panel gráfico ─────────────────────────────────────────
    def _build_grafico_panel(self,
                             colors: dict) -> tuple:
        """Retorna (panel, img_area)."""
        img_area = ft.Container(
            width=800, height=580,
            alignment=ft.Alignment(0, 0),
            bgcolor=ft.Colors.with_opacity(
                0.04, colors["button_bg"]),
            border_radius=10,
            border=ft.Border.all(1, colors["panel_border"]),
            content=ft.Column([
                ft.ProgressRing(
                    width=40, height=40,
                    color=colors["button_bg"]),
                ft.Text(I18n.t("api_mapas.iniciando"), size=13,
                        color=colors["text_secondary"]),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               alignment=ft.MainAxisAlignment.CENTER),
        )

        def _regen(e=None):
            if not self.controller.tiene_datos():
                self._snack(I18n.t("api_mapas.sin_datos"),
                            ft.Colors.AMBER_700)
                return
            img_area.content = ft.Column([
                ft.ProgressRing(
                    width=40, height=40,
                    color=colors["button_bg"]),
                ft.Text(I18n.t("api_mapas.iniciando"), size=13,
                        color=colors["text_secondary"]),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               alignment=ft.MainAxisAlignment.CENTER)
            try:
                img_area.update()
            except Exception:
                pass
            self.page.run_thread(
                lambda: self._regen_grafico(
                    img_area, colors))

        btn_regen = ft.FilledTonalButton(
            I18n.t("api_mapas.regenerar"),
            icon=ft.Icons.REFRESH,
            on_click=_regen,
        )
        BT.register(btn_regen, "api_mapas.regenerar")

        panel = ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.SHOW_CHART,
                                color=ft.Colors.WHITE),
                        ft.Text(
                            I18n.t("api_mapas.grafico_titulo"),
                            color=ft.Colors.WHITE,
                            weight=ft.FontWeight.BOLD),
                        ft.Container(expand=True),
                        btn_regen,
                    ], spacing=8),
                    padding=ft.Padding(
                        left=14, top=8, right=14, bottom=8),
                    bgcolor=colors["button_bg"],
                    border_radius=ft.BorderRadius(
                        top_left=8, top_right=8,
                        bottom_left=0, bottom_right=0),
                ),
                ft.Container(
                    content=img_area,
                    padding=ft.Padding.all(10),
                    bgcolor=colors["background"],
                ),
            ], spacing=0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
        )
        return panel, img_area

    # ── Panel tabla ───────────────────────────────────────────
    def _build_tabla(self, colors: dict) -> tuple:
        """Retorna (panel, tabla_col)."""
        COLS = ['id', 'RA', 'DEC',
                'flujo_neto', 'mag_catalogo','catalogo_tipo', 'zp_individual',
                'snr', 'tiene_superposicion',
                'nivel_criticidad']

        tabla_col = ft.Column(spacing=0)

        def _update_btn_elim():
            n = sum(1 for v in self._sel.values() if v)
            self._btn_elim.text = (
                f"{I18n.t('api_mapas.eliminar_sel')} ({n})")
            self._btn_elim.disabled = (n == 0)
            try:
                self._btn_elim.update()
            except Exception:
                pass

        def _fmt(val):
            try:
                if pd.isna(val):
                    return "N/A"
            except Exception:
                pass
            if isinstance(val, bool):
                return I18n.t("seleccion_estrellas.tabla_si" if val else "seleccion_estrellas.tabla_no")
            if isinstance(val, float):
                return (f"{val:.3f}"
                        if abs(val) < 1000
                        else f"{val:.2e}")
            s = str(val)
            return s[:14] + "…" if len(s) > 14 else s

        def _rebuild():
            tabla_col.controls.clear()
            df = self.controller.get_datos_csv()
            if df is None or df.empty:
                tabla_col.controls.append(
                    ft.Text(I18n.t("api_mapas.sin_datos"),
                            color=colors["text_secondary"],
                            italic=True))
                return

            cols = [c for c in COLS if c in df.columns]

            def _sel_all(e):
                for id_ in df['id']:
                    self._sel[id_] = e.control.value
                _rebuild()
                _update_btn_elim()
                try:
                    tabla_col.update()
                    self.page.update()
                except Exception:
                    pass

            # Encabezado
            h_cells = [
                ft.Container(
                    content=ft.Checkbox(
                        value=False,
                        on_change=_sel_all,
                        tooltip=I18n.t("api_mapas.seleccionar_todo")),
                    width=44,
                    alignment=ft.Alignment(0, 0),
                    border=ft.Border.all(
                        1, colors["panel_border"]))
            ]
            for c in cols:
                h_cells.append(ft.Container(
                    content=ft.Text(
                        c, size=11,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.CENTER,
                        overflow=ft.TextOverflow.ELLIPSIS),
                    width=120,
                    alignment=ft.Alignment(0, 0),
                    padding=ft.Padding.all(4),
                    border=ft.Border.all(
                        1, colors["panel_border"])))

            tabla_col.controls.append(ft.Container(
                content=ft.Row(
                    h_cells, spacing=0,
                    scroll=ft.ScrollMode.ALWAYS),
                bgcolor=ft.Colors.with_opacity(
                    0.12, colors["button_bg"]),
                height=40,
            ))

            # Filas
            filas_lv = ft.ListView(spacing=0, height=280)

            for _, row in df.iterrows():
                id_    = row['id']
                is_sel = self._sel.get(id_, False)

                def _on_check(e, i=id_):
                    self._sel[i] = e.control.value
                    _update_btn_elim()

                cells = [
                    ft.Container(
                        content=ft.Checkbox(
                            value=is_sel,
                            on_change=_on_check),
                        width=44,
                        alignment=ft.Alignment(0, 0),
                        border=ft.Border.all(
                            1, colors["panel_border"]))
                ]

                for c in cols:
                    crit = str(row.get(
                        'nivel_criticidad', 'ninguno'))
                    bg = (
                        ft.Colors.with_opacity(
                            0.12, ft.Colors.RED_400)
                        if crit == 'alto' else
                        ft.Colors.with_opacity(
                            0.08, ft.Colors.ORANGE_400)
                        if crit == 'medio' else
                        ft.Colors.with_opacity(
                            0.06, colors["button_bg"])
                        if is_sel else None
                    )
                    cells.append(ft.Container(
                        content=ft.Text(
                            _fmt(row[c]), size=11,
                            text_align=ft.TextAlign.CENTER,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            tooltip=str(row[c])),
                        width=120,
                        alignment=ft.Alignment(0, 0),
                        padding=ft.Padding.all(3),
                        bgcolor=bg,
                        border=ft.Border.all(
                            1, colors["panel_border"])))

                filas_lv.controls.append(ft.Container(
                    content=ft.Row(
                        cells, spacing=0,
                        scroll=ft.ScrollMode.ALWAYS),
                    height=34,
                ))

            info = ft.Text(
                f"{len(df)} estrellas",
                size=11,
                color=colors["text_secondary"],
                italic=True)

            tabla_col.controls.extend([info, filas_lv])

        _rebuild()
        self._rebuild_tabla = _rebuild

        panel = ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.TABLE_CHART,
                                color=ft.Colors.WHITE),
                        ft.Text(
                            I18n.t("api_mapas.tabla_titulo"),
                            color=ft.Colors.WHITE,
                            weight=ft.FontWeight.BOLD),
                    ], spacing=8),
                    padding=ft.Padding(
                        left=14, top=8, right=14, bottom=8),
                    bgcolor=colors["button_bg"],
                    border_radius=ft.BorderRadius(
                        top_left=8, top_right=8,
                        bottom_left=0, bottom_right=0),
                ),
                ft.Container(
                    content=ft.Column(
                        [tabla_col], spacing=8),
                    padding=ft.Padding.all(12),
                    bgcolor=colors["background"],
                ),
            ], spacing=0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
        )
        return panel, tabla_col

    # ── Render ────────────────────────────────────────────────
    def render(self):
        colors = get_colors(self.page)
        ctrl   = self.controller

        # ── Estado / progreso ──────────────────────────────
        status_icon = ft.Icon(
            ft.Icons.HOURGLASS_EMPTY,
            color=ft.Colors.ORANGE_400, size=32)
        status_text = ft.Text(
            I18n.t("api_mapas.procesando"),
            size=16, weight=ft.FontWeight.BOLD,
            color=colors["text_primary"])
        prog_bar = ft.ProgressBar(
            value=0, visible=True,
            color=colors["button_bg"],
            bgcolor=ft.Colors.with_opacity(
                0.15, colors["button_bg"]))
        prog_text = ft.Text(
            I18n.t("api_mapas.iniciando"),
            size=12, color=colors["text_secondary"])

        # ── Reintentar descarga (si hay Job ID persistido) ──
        retry_row = ft.Row([], spacing=10, visible=False)

        panel_prog = ft.Container(
            content=ft.Column([
                ft.Row([status_icon, status_text],
                       spacing=10),
                ft.Container(height=6),
                prog_bar,
                prog_text,
                retry_row,
            ], spacing=4),
            padding=ft.Padding.all(14),
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(
                0.06, colors["button_bg"]),
            border=ft.Border.all(1, colors["panel_border"]),
        )

        # ── Paneles ocultos hasta completar ───────────────
        resumen_cont = ft.Container(visible=False)
        graf_panel   = ft.Container(visible=False)
        tabla_panel  = ft.Container(visible=False)

        img_area_ref  = [None]
        tabla_col_ref = [None]

        # ── Botones ───────────────────────────────────────
        self._btn_elim = ft.FilledButton(
            f"{I18n.t('api_mapas.eliminar_sel')} (0)",
            icon=ft.Icons.DELETE_OUTLINE,
            disabled=True,
            style=ft.ButtonStyle(
                bgcolor=ft.Colors.RED_400,
                color=ft.Colors.WHITE),
        )
        btn_limpiar = ft.OutlinedButton(
            I18n.t("api_mapas.limpiar_sel"),
            icon=ft.Icons.CLEAR_ALL,
        )
        btn_continuar = ft.FilledButton(
            I18n.t("api_mapas.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            disabled=True,
            on_click=lambda e: self.router.navigate("/seleccion_estrellas"),
        )
        BT.register(self._btn_elim,
                    "api_mapas.eliminar_sel")
        BT.register(btn_limpiar, "api_mapas.limpiar_sel")
        BT.register(btn_continuar, "api_mapas.continuar")

        barra_acciones = ft.Container(
            content=ft.Row([
                btn_limpiar,
                self._btn_elim,
                ft.Container(expand=True),
                btn_continuar,
            ], spacing=10),
            visible=False,
        )

        # ✅ Definir ANTES de _limpiar y _eliminar
        def _update_btn_elim():
            n = sum(1 for v in self._sel.values() if v)
            self._btn_elim.text = (
                f"{I18n.t('api_mapas.eliminar_sel')} ({n})")
            self._btn_elim.disabled = (n == 0)
            try:
                self._btn_elim.update()
            except Exception:
                pass

        def _limpiar(e):
            self._sel.clear()
            _update_btn_elim()
            if self._rebuild_tabla:
                self._rebuild_tabla()
                try:
                    tabla_col_ref[0].update()
                    self.page.update()
                except Exception:
                    pass

        btn_limpiar.on_click = _limpiar

        def _eliminar(e):
            ids = [i for i, v in self._sel.items() if v]
            if not ids:
                return

            def _confirmar(e2):
                self._close_dialog()
                # ✅ Compara el tooltip o usa variable booleana
                # en vez de e2.control.text que no existe
                if e2.control.data == "confirmar":
                    ok, msg = ctrl.eliminar_estrellas(ids)
                    if ok:
                        self._sel.clear()
                        self._snack(msg, ft.Colors.GREEN_700)
                        # Rebuild resumen
                        nuevo = self._build_resumen(colors)
                        resumen_cont.content = nuevo.content
                        resumen_cont.bgcolor  = nuevo.bgcolor
                        resumen_cont.border   = nuevo.border
                        resumen_cont.border_radius = (
                            nuevo.border_radius)
                        resumen_cont.padding  = nuevo.padding
                        # Rebuild tabla
                        if self._rebuild_tabla:
                            self._rebuild_tabla()
                        # Regenera gráfico
                        self.page.run_thread(
                            lambda: self._regen_grafico(
                                img_area_ref[0], colors))
                        _update_btn_elim()
                        try:
                            resumen_cont.update()
                            tabla_col_ref[0].update()
                            self.page.update()
                        except Exception:
                            pass
                    else:
                        self._snack(msg, ft.Colors.RED_700)

            self._confirm_dialog.title = ft.Text(
                I18n.t("api_mapas.confirmar_titulo"),
                weight=ft.FontWeight.BOLD,
                color=colors["text_primary"])
            self._confirm_dialog.content = ft.Container(
                content=ft.Column([
                    ft.Text(
                        I18n.t("api_mapas.confirmar_msg"),
                        color=colors["text_primary"]),
                    ft.Text(
                        f"IDs: {', '.join(map(str, ids))}",
                        weight=ft.FontWeight.BOLD,
                        color=colors["text_primary"]),
                    ft.Text(
                        I18n.t("api_mapas.no_deshacer"),
                        size=11,
                        color=ft.Colors.RED_400,
                        italic=True),
                ], spacing=8),
                padding=ft.Padding.all(16),
                bgcolor=colors["background"],
                border_radius=10,
            )
            self._confirm_dialog.actions = [
                ft.TextButton(
                    I18n.t("api_mapas.cancelar"),
                    data="cancelar",          # ← identificador
                    on_click=_confirmar,
                    style=ft.ButtonStyle(
                        color=colors["text_secondary"])),
                ft.TextButton(
                    I18n.t("api_mapas.eliminar"),
                    data="confirmar",          # ← identificador
                    on_click=_confirmar,
                    style=ft.ButtonStyle(
                        color=ft.Colors.RED_400)),
            ]
            self._open_dialog()

        self._btn_elim.on_click = _eliminar

        # ── Callbacks del análisis ────────────────────────
        def _on_status(msg: str):
            status_text.value = msg
            try:
                status_text.update()
            except Exception:
                pass

        def _on_progress(p: float, msg: str):
            prog_bar.value  = p
            prog_text.value = msg
            try:
                prog_bar.update()
                prog_text.update()
            except Exception:
                pass

        def _on_error(msg: str):
            self._snack(f"❌ {msg}", ft.Colors.RED_700)

        def _on_done(ok: bool, err: str | None):
            def _ui():
                if ok:
                    status_icon.name  = ft.Icons.CHECK_CIRCLE
                    status_icon.color = ft.Colors.GREEN_400
                    status_text.value = I18n.t(
                        "api_mapas.completado")
                    prog_bar.value  = 1.0
                    prog_text.value = "✅ Análisis guardado"

                    ctrl.guardar_csv()

                    # Resumen
                    res_b = self._build_resumen(colors)
                    resumen_cont.content       = res_b.content
                    resumen_cont.bgcolor       = res_b.bgcolor
                    resumen_cont.border        = res_b.border
                    resumen_cont.border_radius = (
                        res_b.border_radius)
                    resumen_cont.padding       = res_b.padding
                    resumen_cont.visible       = True

                    # Gráfico
                    g_panel, img_area = (
                        self._build_grafico_panel(colors))
                    img_area_ref[0]        = img_area
                    graf_panel.content     = g_panel.content
                    graf_panel.border      = g_panel.border
                    graf_panel.border_radius = (
                        g_panel.border_radius)
                    graf_panel.visible     = True

                    # Tabla
                    t_panel, t_col = (
                        self._build_tabla(colors))
                    tabla_col_ref[0]       = t_col
                    tabla_panel.content    = t_panel.content
                    tabla_panel.border     = t_panel.border
                    tabla_panel.border_radius = (
                        t_panel.border_radius)
                    tabla_panel.visible    = True

                    barra_acciones.visible = True
                    btn_continuar.disabled = False

                    # Genera gráfico automáticamente
                    self.page.run_thread(
                        lambda: self._regen_grafico(
                            img_area, colors))
                else:
                    status_icon.name  = ft.Icons.ERROR
                    status_icon.color = ft.Colors.RED_400
                    status_text.value = (
                        f"{I18n.t('api_mapas.error')}"
                        f": {err or ''}")
                    prog_bar.value = 0

                try:
                    status_icon.update()
                    status_text.update()
                    prog_bar.update()
                    prog_text.update()
                    resumen_cont.update()
                    graf_panel.update()
                    tabla_panel.update()
                    barra_acciones.update()
                    btn_continuar.update()
                    self.page.update()
                except Exception:
                    pass

            self.page.run_thread(_ui)

        # ── Validar y lanzar análisis ─────────────────────
        def _mostrar_fallo(msg_v: str):
            status_icon.name  = ft.Icons.ERROR
            status_icon.color = ft.Colors.RED_400
            status_text.value = (
                f"{I18n.t('api_mapas.sin_archivos')}: "
                f"{msg_v}")
            prog_bar.visible = False
            hay_job = ctrl.get_saved_job_id() is not None
            retry_row.visible = hay_job
            retry_row.disabled = False
            self.page.update()

        def _reintentar(e=None):
            job = ctrl.get_saved_job_id()
            retry_row.disabled = True
            retry_row.update()
            status_icon.name  = ft.Icons.CLOUD_DOWNLOAD
            status_icon.color = ft.Colors.ORANGE_400
            status_text.value = (
                I18n.t("api_mapas.redescargando").format(job=job))
            prog_bar.visible = True
            prog_text.value  = I18n.t("api_mapas.redescarga_intento")
            self.page.update()

            def _bg():
                ok_r = ctrl.intentar_redescarga()

                def _ui_r():
                    if ok_r:
                        _lanzar_analisis()
                    else:
                        _mostrar_fallo(
                            I18n.t("api_mapas.redescarga_fallo"))
                self.page.run_thread(_ui_r)

            self.page.run_thread(_bg)

        def _lanzar_analisis():
            ok_v, msg_v = ctrl.validar_archivos()
            if not ok_v:
                _mostrar_fallo(msg_v)
                return
            retry_row.visible = False
            self.page.update()
            ctrl.iniciar_analisis(
                _on_status,
                _on_progress,
                _on_done,
                _on_error,
            )

        if ctrl.get_saved_job_id() is not None:
            retry_row.controls = [
                ft.Text(
                    I18n.t("api_mapas.job_guardado"),
                    size=12,
                    color=colors["text_secondary"],
                    selectable=True,
                ),
                ft.OutlinedButton(
                    I18n.t("api_mapas.reintentar_descarga"),
                    icon=ft.Icons.CLOUD_DOWNLOAD,
                    on_click=_reintentar,
                    style=ft.ButtonStyle(
                        color=ft.Colors.BLUE_700,
                        side=ft.BorderSide(1, ft.Colors.BLUE_400),
                    ),
                ),
            ]

        _lanzar_analisis()

        # ── Layout ────────────────────────────────────────
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        spacing=14,
                        controls=[
                            T("api_mapas.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_MEDIUM,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),
                            panel_prog,
                            resumen_cont,
                            barra_acciones,
                            graf_panel,
                            tabla_panel,
                        ],
                    ),
                    padding=ft.Padding.all(
                        Sizes.PAGE_PADDING),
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

        return MainLayout(
            page=self.page,
            content=content,
            router=self.router,
        )