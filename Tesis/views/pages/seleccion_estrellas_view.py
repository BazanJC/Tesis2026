# views/pages/seleccion_estrellas_view.py
"""
Vista de selección de estrellas de referencia y estudio.
Usa SeleccionEstrellasController para toda la lógica de datos.
"""

import flet as ft
import pandas as pd

from services.field_plot import render_field_b64
from views.layouts.main_layout import MainLayout
from controllers.seleccion_estrellas_controller import SeleccionEstrellasController
from core.i18n import I18n, T, BT
from core.state import AppState
from core import ui_helpers
from configs.theme import get_colors, Sizes


class SeleccionEstrellasView:
    def __init__(self, page, router):
        self.page = page
        self.router = router
        self.controller = SeleccionEstrellasController()
        self._modo = "referencia"

        # Refs a widgets
        self._img_container = None
        self._tabla_col = None
        self._resumen_cont = None
        self._rebuild_tabla = None
        self._plot_viewer = None
        self._plot_image = None
        self._image_generation = 0

        # Cargar datos al iniciar
        ok, msg = self.controller.cargar_datos()
        print(f"[SeleccionView] {msg}")

    # ─────────────────────────────────────────────────────────
    # HELPERS
    # ─────────────────────────────────────────────────────────
    def _snack(self, msg: str, color=None):
        colors = get_colors(self.page)
        ui_helpers.show_snack(
            self.page, msg, bgcolor=color or colors["button_bg"],
        )

    # ─────────────────────────────────────────────────────────
    # IMAGEN
    # ─────────────────────────────────────────────────────────
    def _generar_imagen_b64(self) -> str | None:
        """Delega la gráfica del campo al servicio compartido."""
        img_data = self.controller.get_img_data()
        df = self.controller.get_df()

        if img_data is None or df is None:
            return None

        return render_field_b64(
            img_data,
            df,
            self.controller.get_refs(),
            self.controller.get_estudio(),
        )

    def _actualizar_imagen(self):
        if self._img_container is None:
            return
        self._image_generation += 1
        generation = self._image_generation

        def _gen():
            b64 = self._generar_imagen_b64()
            if generation != self._image_generation:
                return

            update_container = False
            if b64:
                image_src = f"data:image/png;base64,{b64}"
                if self._plot_viewer is None:
                    self._plot_image = ft.Image(
                        src=image_src,
                        width=1400,
                        height=950,
                        fit=ft.BoxFit.CONTAIN,
                        filter_quality=ft.FilterQuality.HIGH,
                    )
                    self._plot_viewer = ft.InteractiveViewer(
                        content=self._plot_image,
                        min_scale=0.2,
                        max_scale=20.0,
                        scale=1.0,
                        boundary_margin=ft.Margin.all(20),
                        constrained=False,
                    )
                    self._img_container.content = self._plot_viewer
                    update_container = True
                else:
                    self._plot_image.src = image_src
                    self._plot_image.update()
            else:
                self._img_container.content = ft.Text(
                    I18n.t("seleccion_estrellas.imagen_error"),
                    color=ft.Colors.GREY_500,
                )
                self._plot_viewer = None
                self._plot_image = None
                update_container = True
            try:
                if update_container:
                    self._img_container.update()
            except Exception:
                pass

        self.page.run_thread(_gen)

    # ─────────────────────────────────────────────────────────
    # RESUMEN
    # ─────────────────────────────────────────────────────────
    def _actualizar_resumen(self, colors: dict):
        if self._resumen_cont is None:
            return

        refs = self.controller.get_refs()
        estudio = self.controller.get_estudio()
        zp_g, zp_e, n_zp = self.controller.calcular_zp_global()
        ok, _ = self.controller.validar_seleccion()
        if ok:
            msg = I18n.t("seleccion_estrellas.estado_completo")
        elif len(refs) < 3:
            msg = I18n.t("seleccion_estrellas.estado_faltan_refs").format(
                n=3 - len(refs)
            )
        else:
            msg = I18n.t("seleccion_estrellas.estado_falta_est")

        est_col = ft.Colors.GREEN_400 if ok else ft.Colors.AMBER_400
        est_ico = ft.Icons.CHECK_CIRCLE if ok else ft.Icons.WARNING_AMBER

        # Chips referencias
        ref_chips = [
            ft.Container(
                content=ft.Text(
                    f"#{r}", size=11, color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD
                ),
                bgcolor=ft.Colors.BLUE_700,
                border_radius=20,
                padding=ft.Padding(left=10, top=3, right=10, bottom=3),
            )
            for r in sorted(refs)
        ] or [
            ft.Text(
                I18n.t("seleccion_estrellas.resumen_ninguna"),
                size=11,
                color=ft.Colors.GREY_500,
                italic=True,
            )
        ]

        est_chip = (
            ft.Container(
                content=ft.Text(
                    f"#{estudio}",
                    size=11,
                    color=ft.Colors.WHITE,
                    weight=ft.FontWeight.BOLD,
                ),
                bgcolor=ft.Colors.RED_700,
                border_radius=20,
                padding=ft.Padding(left=10, top=3, right=10, bottom=3),
            )
            if estudio is not None
            else ft.Text(
                I18n.t("seleccion_estrellas.resumen_ninguna"),
                size=11,
                color=ft.Colors.GREY_500,
                italic=True,
            )
        )

        if pd.notna(zp_g):
            zp_txt = I18n.t("seleccion_estrellas.resumen_zp_ok").format(
                zp=f"{zp_g:.4f}",
                err=f"{zp_e:.4f}",
                n=n_zp,
            )
            zp_col = ft.Colors.GREEN_400 if len(refs) >= 3 else ft.Colors.AMBER_400
        else:
            zp_txt = I18n.t("seleccion_estrellas.resumen_zp_vacio")
            zp_col = ft.Colors.GREY_500

        self._resumen_cont.content = ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(est_ico, color=est_col, size=18),
                            ft.Text(
                                msg, size=13, color=est_col, weight=ft.FontWeight.BOLD
                            ),
                        ],
                        spacing=8,
                    ),
                    padding=ft.Padding.all(10),
                    border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.1, est_col),
                ),
                ft.Divider(color=colors["panel_border"]),
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text(
                                    I18n.t("seleccion_estrellas.resumen_refs"),
                                    size=12,
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.BLUE_300,
                                ),
                                ft.Row(ref_chips, spacing=6, wrap=True),
                            ],
                            spacing=6,
                            expand=True,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    I18n.t("seleccion_estrellas.resumen_estudio"),
                                    size=12,
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.RED_300,
                                ),
                                est_chip,
                            ],
                            spacing=6,
                        ),
                    ],
                    spacing=20,
                ),
                ft.Container(
                    content=ft.Text(
                        zp_txt, size=12, color=zp_col, font_family="monospace"
                    ),
                    padding=ft.Padding.all(8),
                    border_radius=6,
                    bgcolor=ft.Colors.with_opacity(0.08, zp_col),
                ),
            ],
            spacing=10,
        )

        try:
            self._resumen_cont.update()
        except Exception:
            pass

    # ─────────────────────────────────────────────────────────
    # TABLA
    # ─────────────────────────────────────────────────────────
    def _build_tabla(self, colors: dict) -> ft.Column:
        COLS = [
            "id",
            "RA",
            "DEC",
            "mag_catalogo",
            "catalogo_tipo",
            "mag_instrumental",
            "snr",
            "zp_individual",
            "error_mag",
        ]

        tabla_col = ft.Column(spacing=0)
        self._tabla_col = tabla_col

        def _fmt(val):
            try:
                if pd.isna(val):
                    return "—"
            except Exception:
                pass
            if isinstance(val, bool):
                return I18n.t(
                    "seleccion_estrellas.tabla_si"
                    if val
                    else "seleccion_estrellas.tabla_no"
                )
            if isinstance(val, float):
                return f"{val:.3f}" if abs(val) < 1000 else f"{val:.2e}"
            s = str(val)
            return s[:14] + "…" if len(s) > 14 else s

        def _rebuild():
            tabla_col.controls.clear()
            df = self.controller.get_df()
            if df is None or df.empty:
                tabla_col.controls.append(
                    ft.Text(
                        I18n.t("seleccion_estrellas.tabla_sin_datos"),
                        color=colors["text_secondary"],
                        italic=True,
                    )
                )
                return

            refs = self.controller.get_refs()
            estudio = self.controller.get_estudio()
            cols = [c for c in COLS if c in df.columns]

            # Encabezado
            h_cells = [
                ft.Container(
                    content=ft.Text(
                        I18n.t("seleccion_estrellas.tabla_rol"),
                        size=10,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    width=80,
                    alignment=ft.Alignment(0, 0),
                    padding=ft.Padding.all(4),
                    border=ft.Border.all(1, colors["panel_border"]),
                )
            ]
            for c in cols:
                h_cells.append(
                    ft.Container(
                        content=ft.Text(
                            c,
                            size=10,
                            weight=ft.FontWeight.BOLD,
                            text_align=ft.TextAlign.CENTER,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        width=110,
                        alignment=ft.Alignment(0, 0),
                        padding=ft.Padding.all(4),
                        border=ft.Border.all(1, colors["panel_border"]),
                    )
                )

            tabla_col.controls.append(
                ft.Container(
                    content=ft.Row(h_cells, spacing=0, scroll=ft.ScrollMode.ALWAYS),
                    bgcolor=ft.Colors.with_opacity(0.15, colors["button_bg"]),
                    height=40,
                )
            )

            filas_lv = ft.ListView(spacing=0, height=300)

            for _, row in df.iterrows():
                eid = row["id"]
                is_ref = eid in refs
                is_est = eid == estudio
                puede_ref = self.controller.puede_ser_referencia(eid)

                row_bg = (
                    ft.Colors.with_opacity(0.15, ft.Colors.BLUE_400)
                    if is_ref
                    else ft.Colors.with_opacity(0.15, ft.Colors.RED_400)
                    if is_est
                    else None
                )

                # Celda rol
                if is_ref:
                    rol_cell = ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(
                                    ft.Icons.CIRCLE, color=ft.Colors.BLUE_400, size=10
                                ),
                                ft.Text(
                                    I18n.t("seleccion_estrellas.tabla_ref_corto"),
                                    size=10,
                                    color=ft.Colors.BLUE_300,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            spacing=3,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                        bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.BLUE_400),
                        border_radius=6,
                        padding=ft.Padding.all(3),
                    )
                elif is_est:
                    rol_cell = ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(
                                    ft.Icons.CIRCLE, color=ft.Colors.RED_400, size=10
                                ),
                                ft.Text(
                                    I18n.t("seleccion_estrellas.tabla_est_corto"),
                                    size=10,
                                    color=ft.Colors.RED_300,
                                    weight=ft.FontWeight.BOLD,
                                ),
                            ],
                            spacing=3,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                        bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.RED_400),
                        border_radius=6,
                        padding=ft.Padding.all(3),
                    )
                else:
                    rol_cell = ft.Text(
                        "—",
                        size=10,
                        color=colors["text_secondary"],
                        text_align=ft.TextAlign.CENTER,
                    )

                def _on_tap(e, i=eid, pr=puede_ref):
                    if self._modo == "referencia":
                        ok, _ = self.controller.toggle_referencia(i)
                        if not ok:
                            key = (
                                "alerta_sin_catalogo"
                                if not pr
                                else "alerta_ya_estudio"
                            )
                            self._snack(
                                "⚠️ "
                                + I18n.t(f"seleccion_estrellas.{key}").format(id=i),
                                ft.Colors.AMBER_700,
                            )
                            return
                    else:
                        ok, _ = self.controller.set_estudio(i)
                        if not ok:
                            self._snack(
                                "⚠️ "
                                + I18n.t("seleccion_estrellas.alerta_ya_ref").format(
                                    id=i
                                ),
                                ft.Colors.AMBER_700,
                            )
                            return

                    _rebuild()
                    self._actualizar_imagen()
                    self._actualizar_resumen(colors)
                    try:
                        tabla_col.update()
                        self.page.update()
                    except Exception:
                        pass

                cells = [
                    ft.Container(
                        content=rol_cell,
                        width=80,
                        alignment=ft.Alignment(0, 0),
                        border=ft.Border.all(1, colors["panel_border"]),
                    )
                ]

                for c in cols:
                    val = row[c] if c in row.index else "—"
                    extra_bg = (
                        ft.Colors.with_opacity(0.10, ft.Colors.AMBER_400)
                        if c == "mag_catalogo" and not puede_ref
                        else None
                    )
                    cells.append(
                        ft.Container(
                            content=ft.Text(
                                _fmt(val),
                                size=11,
                                text_align=ft.TextAlign.CENTER,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                tooltip=str(val),
                            ),
                            width=110,
                            alignment=ft.Alignment(0, 0),
                            padding=ft.Padding.all(3),
                            bgcolor=extra_bg,
                            border=ft.Border.all(1, colors["panel_border"]),
                        )
                    )

                tooltip = (
                    I18n.t("seleccion_estrellas.tabla_tooltip_ref")
                    if puede_ref
                    else I18n.t("seleccion_estrellas.tabla_tooltip_nocat")
                )

                filas_lv.controls.append(
                    ft.GestureDetector(
                        content=ft.Container(
                            content=ft.Row(
                                cells, spacing=0, scroll=ft.ScrollMode.ALWAYS
                            ),
                            height=36,
                            bgcolor=row_bg,
                            border=ft.Border(
                                bottom=ft.BorderSide(1, colors["panel_border"])
                            ),
                            tooltip=tooltip,
                        ),
                        on_tap=_on_tap,
                    )
                )

            tabla_col.controls.extend(
                [
                    ft.Text(
                        I18n.t("seleccion_estrellas.tabla_count_hint").format(
                            count=len(df)
                        ),
                        size=11,
                        color=colors["text_secondary"],
                        italic=True,
                    ),
                    filas_lv,
                ]
            )

        _rebuild()
        self._rebuild_tabla = _rebuild
        return tabla_col

    # ─────────────────────────────────────────────────────────
    # RENDER
    # ─────────────────────────────────────────────────────────
    def render(self):
        colors = get_colors(self.page)

        # ── Imagen ────────────────────────────────────────
        self._img_container = ft.Container(
            width=1120,
            height=780,
            alignment=ft.Alignment(0, 0),
            bgcolor=ft.Colors.with_opacity(0.06, colors["button_bg"]),
            border_radius=12,
            border=ft.Border.all(1, colors["panel_border"]),
            content=ft.Column(
                [
                    ft.ProgressRing(width=48, height=48, color=colors["button_bg"]),
                    ft.Text(
                        I18n.t("seleccion_estrellas.imagen_cargando"),
                        size=14,
                        color=colors["text_secondary"],
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )

        # ── Selector de modo ──────────────────────────────
        lbl_ref = ft.Text(
            I18n.t("seleccion_estrellas.modo_referencia"),
            size=13,
            color=ft.Colors.WHITE,
            weight=ft.FontWeight.BOLD,
        )
        lbl_est = ft.Text(
            I18n.t("seleccion_estrellas.modo_estudio"),
            size=13,
            color=ft.Colors.BLUE_300,
        )

        btn_ref = ft.Container(
            content=lbl_ref,
            bgcolor=ft.Colors.BLUE_700,
            border_radius=ft.BorderRadius(
                top_left=8, top_right=0, bottom_left=8, bottom_right=0
            ),
            padding=ft.Padding.all(10),
            width=230,
        )
        btn_est = ft.Container(
            content=lbl_est,
            bgcolor=ft.Colors.BLUE_100,
            border_radius=ft.BorderRadius(
                top_left=0, top_right=8, bottom_left=0, bottom_right=8
            ),
            padding=ft.Padding.all(10),
            width=210,
        )

        def _switch_modo(modo: str):
            self._modo = modo
            if modo == "referencia":
                btn_ref.bgcolor = ft.Colors.BLUE_700
                btn_est.bgcolor = ft.Colors.BLUE_100
                lbl_ref.color = ft.Colors.WHITE
                lbl_est.color = ft.Colors.BLUE_300
                lbl_ref.weight = ft.FontWeight.BOLD
                lbl_est.weight = ft.FontWeight.NORMAL
            else:
                btn_ref.bgcolor = ft.Colors.BLUE_100
                btn_est.bgcolor = ft.Colors.RED_700
                lbl_ref.color = ft.Colors.BLUE_300
                lbl_est.color = ft.Colors.WHITE
                lbl_ref.weight = ft.FontWeight.NORMAL
                lbl_est.weight = ft.FontWeight.BOLD
            try:
                btn_ref.update()
                btn_est.update()
            except Exception:
                pass

        btn_ref.on_click = lambda e: _switch_modo("referencia")
        btn_est.on_click = lambda e: _switch_modo("estudio")

        selector_modo = ft.Row(
            [
                ft.Text(
                    I18n.t("seleccion_estrellas.modo_label"),
                    size=13,
                    color=colors["text"],
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Row([btn_ref, btn_est], spacing=0),
                ft.Container(expand=True),
                ft.Text(
                    I18n.t("seleccion_estrellas.modo_hint"),
                    size=11,
                    color=colors["text_secondary"],
                    italic=True,
                ),
            ],
            spacing=12,
        )

        # ── Resumen ───────────────────────────────────────
        self._resumen_cont = ft.Container(
            content=ft.Text(
                I18n.t("seleccion_estrellas.resumen_hint"),
                size=12,
                color=colors["text_secondary"],
                italic=True,
            ),
            padding=ft.Padding.all(14),
            border_radius=10,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
        )

        # ── Tabla ─────────────────────────────────────────
        tabla_col = self._build_tabla(colors)
        panel_tabla = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(ft.Icons.TABLE_CHART, color=ft.Colors.WHITE),
                                ft.Text(
                                    I18n.t("seleccion_estrellas.tabla_titulo"),
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Container(expand=True),
                                ft.Text(
                                    I18n.t("seleccion_estrellas.tabla_sin_catalogo"),
                                    size=10,
                                    color=ft.Colors.AMBER_200,
                                    italic=True,
                                ),
                            ],
                            spacing=8,
                        ),
                        padding=ft.Padding(left=14, top=8, right=14, bottom=8),
                        bgcolor=colors["button_bg"],
                        border_radius=ft.BorderRadius(
                            top_left=8, top_right=8, bottom_left=0, bottom_right=0
                        ),
                    ),
                    ft.Container(
                        content=ft.Column([tabla_col], spacing=0),
                        padding=ft.Padding.all(10),
                        bgcolor=colors["background"],
                    ),
                ],
                spacing=0,
            ),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
        )

        # ── Botones ───────────────────────────────────────
        btn_limpiar = ft.OutlinedButton(
            I18n.t("seleccion_estrellas.btn_limpiar"),
            icon=ft.Icons.CLEAR_ALL,
            on_click=lambda e: self._limpiar(colors),
        )

        btn_guardar = ft.FilledButton(
            I18n.t("seleccion_estrellas.btn_guardar"),
            icon=ft.Icons.SAVE,
            on_click=lambda e: self._on_guardar(colors),
        )
        BT.register(btn_guardar, "seleccion_estrellas.btn_guardar")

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
                        horizontal_alignment=(ft.CrossAxisAlignment.CENTER),
                        controls=[
                            ft.Text(
                                I18n.t("seleccion_estrellas.titulo"),
                                size=22,
                                weight=ft.FontWeight.BOLD,
                                color=colors["text_primary"],
                                text_align=ft.TextAlign.CENTER,
                            ),
                            selector_modo,
                            self._resumen_cont,
                            ft.Container(
                                content=self._img_container,
                                alignment=ft.Alignment(0, 0),
                            ),
                            ft.Text(
                                I18n.t("seleccion_estrellas.imagen_hint"),
                                size=11,
                                italic=True,
                                color=colors["text_secondary"],
                                text_align=ft.TextAlign.CENTER,
                            ),
                            panel_tabla,
                            ft.Row(
                                [
                                    btn_limpiar,
                                    ft.Container(expand=True),
                                    btn_guardar,
                                ],
                                spacing=12,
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
                )
            ],
        )

        # Cargar imagen y resumen al inicio
        self.page.run_thread(lambda: self._actualizar_imagen())
        self._actualizar_resumen(colors)

        return MainLayout(page=self.page, content=content, router=self.router)

    # ── Acciones ──────────────────────────────────────────────
    def _limpiar(self, colors: dict):
        self.controller.limpiar_seleccion()
        if self._rebuild_tabla:
            self._rebuild_tabla()
        self._actualizar_imagen()
        self._actualizar_resumen(colors)
        try:
            if self._tabla_col:
                self._tabla_col.update()
            self.page.update()
        except Exception:
            pass

    def _on_guardar(self, colors: dict):
        ok, msg = self.controller.confirmar_validacion()
        if ok:
            AppState.field_validated = True
            AppState.field_summary = self.controller.build_field_summary()
            self._actualizar_resumen(colors)
            self._snack(
                I18n.t("seleccion_estrellas.campo_listo"),
                ft.Colors.GREEN_700,
            )
            self.router.navigate("/validacion_estrellas")
        else:
            AppState.field_validated = False
            self._actualizar_resumen(colors)
            refs = self.controller.get_refs()
            study = self.controller.get_estudio()
            if len(refs) < 3:
                message = I18n.t(
                    "seleccion_estrellas.campo_faltan_refs"
                ).format(count=3 - len(refs))
            elif study is None:
                message = I18n.t("seleccion_estrellas.campo_falta_estudio")
            else:
                message = I18n.t("seleccion_estrellas.guardado_error").format(
                    msg=msg
                )
            self._snack("⚠️ " + message, ft.Colors.AMBER_700)
