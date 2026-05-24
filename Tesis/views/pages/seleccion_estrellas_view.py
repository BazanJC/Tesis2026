# views/pages/seleccion_estrellas_view.py
"""
Vista de selección de estrellas de referencia y estudio.
Usa SeleccionEstrellasController para toda la lógica de datos.
"""

import flet as ft
import io
import base64
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import Circle
from astropy.visualization import ZScaleInterval, ImageNormalize, AsinhStretch

from views.layouts.main_layout import MainLayout
from controllers.seleccion_estrellas_controller import SeleccionEstrellasController
from core.i18n import I18n, T, BT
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

        # Cargar datos al iniciar
        ok, msg = self.controller.cargar_datos()
        print(f"[SeleccionView] {msg}")

    # ─────────────────────────────────────────────────────────
    # HELPERS
    # ─────────────────────────────────────────────────────────
    def _snack(self, msg: str, color=None):
        colors = get_colors(self.page)
        self.page.snack_bar = ft.SnackBar(
            content=ft.Text(msg, color=ft.Colors.WHITE),
            bgcolor=color or colors["button_bg"],
            open=True,
        )
        self.page.update()

    # ─────────────────────────────────────────────────────────
    # IMAGEN
    # ─────────────────────────────────────────────────────────
    def _generar_imagen_b64(self) -> str | None:
        img_data = self.controller.get_img_data()
        df = self.controller.get_df()

        if img_data is None or df is None:
            return None

        refs = self.controller.get_refs()
        estudio = self.controller.get_estudio()

        try:
            plt.style.use("dark_background")

            fig, ax = plt.subplots(figsize=(18, 13), facecolor="#070b14")

            ax.set_facecolor("#070b14")

            # =========================================================
            # NORMALIZACIÓN MEJORADA
            # =========================================================
            norm = ImageNormalize(
                img_data, interval=ZScaleInterval(), stretch=AsinhStretch(a=0.08)
            )

            ax.imshow(
                img_data,
                cmap="inferno",
                norm=norm,
                origin="lower",
                interpolation="nearest",  # <- MÁS NÍTIDO
                alpha=1.0,
            )

            # =========================================================
            # GRID SUTIL
            # =========================================================
            ax.grid(color="white", alpha=0.05, linestyle="--", linewidth=0.4)

            # =========================================================
            # DIBUJAR ESTRELLAS
            # =========================================================
            for _, row in df.iterrows():
                eid = row["id"]

                xp = float(row["x_pixel"])
                yp = float(row["y_pixel"])

                mag_cat = row.get("mag_catalogo", np.nan)

                is_ref = eid in refs
                is_est = eid == estudio

                # -----------------------------------------------------
                # ESTILO SEGÚN TIPO
                # -----------------------------------------------------
                if is_ref:
                    edge_color = "#2da8ff"
                    text_color = "#5cc0ff"

                    radius = 34
                    lw = 2.8

                    label = (
                        f"{eid}\nMAG {float(mag_cat):.2f}"
                        if pd.notna(mag_cat)
                        else f"{eid}"
                    )

                    z = 10

                elif is_est:
                    edge_color = "#ff4d4d"
                    text_color = "#ff8080"

                    radius = 34
                    lw = 3.0

                    label = f"{eid}"

                    z = 11

                else:
                    edge_color = "#b0bec5"
                    text_color = "#eceff1"

                    radius = 20
                    lw = 1.2

                    label = f"{eid}"

                    z = 5

                # -----------------------------------------------------
                # CÍRCULO PRINCIPAL
                # -----------------------------------------------------
                circ = Circle(
                    (xp, yp),
                    radius=radius,
                    fill=False,
                    edgecolor=edge_color,
                    linewidth=lw,
                    alpha=0.95,
                    zorder=z,
                )

                ax.add_patch(circ)

                # -----------------------------------------------------
                # GLOW EXTERIOR
                # -----------------------------------------------------
                glow = Circle(
                    (xp, yp),
                    radius=radius + 1.5,
                    fill=False,
                    edgecolor=edge_color,
                    linewidth=6,
                    alpha=0.10,
                    zorder=z - 1,
                )

                ax.add_patch(glow)

                # -----------------------------------------------------
                # TEXTO MEJORADO
                # -----------------------------------------------------
                txt = ax.text(
                    xp + radius + 8,
                    yp,
                    label,
                    fontsize=11 if (is_ref or is_est) else 9,
                    color=text_color,
                    va="center",
                    ha="left",
                    fontweight="bold",
                    zorder=z + 2,
                    bbox=dict(
                        boxstyle="round,pad=0.25",
                        facecolor="black",
                        edgecolor="none",
                        alpha=0.55,
                    ),
                )

                txt.set_path_effects([pe.withStroke(linewidth=3.2, foreground="black")])

            # =========================================================
            # LEYENDA PROFESIONAL
            # =========================================================
            from matplotlib.lines import Line2D

            handles = [
                Line2D(
                    [0], [0], color="#2da8ff", lw=3, label=f"Referencia ({len(refs)})"
                ),
                Line2D(
                    [0],
                    [0],
                    color="#ff4d4d",
                    lw=3,
                    label=f"Estudio ({1 if estudio else 0})",
                ),
                Line2D([0], [0], color="#b0bec5", lw=1.5, label="No seleccionado"),
            ]

            leg = ax.legend(
                handles=handles,
                loc="upper right",
                fontsize=10,
                framealpha=0.85,
                facecolor="#101722",
                edgecolor="#263238",
            )

            for t in leg.get_texts():
                t.set_color("white")

            # =========================================================
            # TÍTULO
            # =========================================================
            ax.set_title(
                "SELECCIÓN DE ESTRELLAS",
                fontsize=18,
                color="#e3f2fd",
                pad=18,
                fontweight="bold",
            )

            # =========================================================
            # EJES
            # =========================================================
            ax.set_xlabel("X (pixeles)", fontsize=11, color="#90a4ae")

            ax.set_ylabel("Y (pixeles)", fontsize=11, color="#90a4ae")

            ax.tick_params(colors="#78909c", labelsize=9)

            # =========================================================
            # BORDES
            # =========================================================
            for spine in ax.spines.values():
                spine.set_color("#37474f")
                spine.set_linewidth(1.2)

            fig.tight_layout()

            # =========================================================
            # EXPORTAR
            # =========================================================
            buf = io.BytesIO()

            fig.savefig(
                buf, format="png", dpi=130, bbox_inches="tight", facecolor="#070b14"
            )

            plt.close(fig)

            buf.seek(0)

            return base64.b64encode(buf.read()).decode("utf-8")

        except Exception as e:
            print(f"[SeleccionView] Error imagen: {e}")

            plt.close("all")

            return None

    def _actualizar_imagen(self):
        if self._img_container is None:
            return
        self._img_container.content = ft.Column(
            [
                ft.ProgressRing(width=40, height=40, color=ft.Colors.BLUE_400),
                ft.Text("Actualizando imagen...", size=12, color=ft.Colors.GREY_400),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
        )
        try:
            self._img_container.update()
        except Exception:
            pass

        def _gen():
            b64 = self._generar_imagen_b64()
            if b64:
                self._img_container.content = ft.InteractiveViewer(
                    content=ft.Image(
                        src=f"data:image/png;base64,{b64}",
                        width=1400,
                        height=950,
                        fit=ft.BoxFit.CONTAIN,
                        filter_quality=ft.FilterQuality.HIGH,
                    ),
                    min_scale=0.2,
                    max_scale=20.0,
                    scale=1.0,
                    boundary_margin=ft.Margin.all(20),
                    constrained=False,
                )
            else:
                self._img_container.content = ft.Text(
                    "Sin imagen disponible", color=ft.Colors.GREY_500
                )
            try:
                self._img_container.update()
                self.page.update()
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
        ok, msg = self.controller.validar_seleccion()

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
        ] or [ft.Text("Ninguna", size=11, color=ft.Colors.GREY_500, italic=True)]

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
            else ft.Text("Ninguna", size=11, color=ft.Colors.GREY_500, italic=True)
        )

        if pd.notna(zp_g):
            zp_txt = f"ZP global: {zp_g:.4f} ± {zp_e:.4f}  (N={n_zp})"
            zp_col = ft.Colors.GREEN_400 if len(refs) >= 3 else ft.Colors.AMBER_400
        else:
            zp_txt = "ZP global: — (necesita ≥3 refs con mag catálogo)"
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
                                    "🔵 Referencias:",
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
                                    "🔴 Estrella de estudio:",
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
                return "Sí" if val else "No"
            if isinstance(val, float):
                return f"{val:.3f}" if abs(val) < 1000 else f"{val:.2e}"
            s = str(val)
            return s[:14] + "…" if len(s) > 14 else s

        def _rebuild():
            tabla_col.controls.clear()
            df = self.controller.get_df()
            if df is None or df.empty:
                tabla_col.controls.append(
                    ft.Text("Sin datos", color=colors["text_secondary"], italic=True)
                )
                return

            refs = self.controller.get_refs()
            estudio = self.controller.get_estudio()
            cols = [c for c in COLS if c in df.columns]

            # Encabezado
            h_cells = [
                ft.Container(
                    content=ft.Text(
                        "Rol",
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
                                    "REF",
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
                                    "EST",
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
                        ok, msg = self.controller.toggle_referencia(i)
                        if not ok:
                            self._snack(f"⚠️ {msg}", ft.Colors.AMBER_700)
                            return
                    else:
                        ok, msg = self.controller.set_estudio(i)
                        if not ok:
                            self._snack(f"⚠️ {msg}", ft.Colors.AMBER_700)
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
                    "✅ Tiene mag catálogo — puede ser referencia"
                    if puede_ref
                    else "⚠️ Sin mag catálogo — solo estudio"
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
                        f"{len(df)} estrellas  —  toca una fila para seleccionar",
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
                        "Cargando imagen...", size=14, color=colors["text_secondary"]
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )

        # ── Selector de modo ──────────────────────────────
        lbl_ref = ft.Text(
            "🔵 Seleccionar Referencia",
            size=13,
            color=ft.Colors.WHITE,
            weight=ft.FontWeight.BOLD,
        )
        lbl_est = ft.Text("🔴 Seleccionar Estudio", size=13, color=ft.Colors.BLUE_300)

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
                    "Modo:", size=13, color=colors["text"], weight=ft.FontWeight.BOLD
                ),
                ft.Row([btn_ref, btn_est], spacing=0),
                ft.Container(expand=True),
                ft.Text(
                    "🔵 toca fila = referencia  │  🔴 toca fila = estudio",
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
                "Selecciona estrellas para ver el resumen",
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
                                    "Estrellas disponibles",
                                    color=ft.Colors.WHITE,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Container(expand=True),
                                ft.Text(
                                    "⚠️ amarillo = sin mag catálogo",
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
            "Limpiar selección",
            icon=ft.Icons.CLEAR_ALL,
            on_click=lambda e: self._limpiar(colors),
        )

        btn_guardar = ft.FilledButton(
            "Guardar y Continuar →",
            icon=ft.Icons.SAVE,
            on_click=lambda e: self._on_guardar(colors),
        )
        BT.register(btn_guardar, "api_mapas.continuar")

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
                                "🌟 Selección de Estrellas",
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
                                "Rueda del mouse = zoom  │  Arrastra = mover",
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
        ok, msg = self.controller.guardar_csv()
        if ok:
            self._snack(f"✅ {msg}", ft.Colors.GREEN_700)
        else:
            self._snack(f"⚠️ {msg}", ft.Colors.AMBER_700)
