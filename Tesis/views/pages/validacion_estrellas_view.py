# views/pages/validacion_estrellas_view.py
"""
Paso 2 del flujo de fotometría: revisión de los frames del campo.

Permite revisar la categoría de cada frame (buenas / borrosas / malas /
sin_estrellas) tal como lo clasificó el modelo, corregirla cuando el
clasificador erró, y continuar al tracking con las categorías finales.
Las correcciones se escriben en el CSV del clasificador, que es el mismo
fuente que TrackingService.frame_categories consultará en el paso 3.
"""

import os
from pathlib import Path

import flet as ft

from configs.theme import get_colors, Sizes
from controllers.validacion_estrellas_controller import (
    ValidacionEstrellasController,
)
from core.i18n import I18n
from core.state import AppState
from core import ui_helpers
from views.layouts.main_layout import MainLayout


BUENAS = {"buenas", "buena", "good", "good_frames"}
DEGRADADAS = {
    "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
    "blurred", "bad", "poor",
}
CATEGORIAS_ELEGIBLES = ["buenas", "borrosas", "malas", "sin_estrellas"]


class ValidacionEstrellasView:
    def __init__(self, page, router):
        self.page = page
        self.router = router
        self.controller = ValidacionEstrellasController()

        self.frames = self.controller.get_frames()
        self.frame_categories = self.controller.get_frame_categories(self.frames)

        self._status = None
        self._summary = None
        self._list_ref = None
        self._btn_continue = None

        # Gráfica del campo (nodos) — se genera en segundo plano
        self._plot_container = None
        self._plot_image = None
        self._plot_viewer = None
        self._plot_generation = 0

    # ── Estilo por categoría ───────────────────────────────────
    @staticmethod
    def _cat_label(cat: str) -> str:
        c = str(cat or "").strip().casefold()
        if c in BUENAS:
            return I18n.t("tracking.categoria_buenas")
        if c in DEGRADADAS:
            return I18n.t("tracking.categoria_malas")
        return I18n.t("validacion_estrellas.ninguna")

    @staticmethod
    def _cat_color(cat: str) -> str:
        c = str(cat or "").strip().casefold()
        if c in BUENAS:
            return ft.Colors.GREEN_800
        if c in DEGRADADAS:
            return ft.Colors.AMBER_900
        return ft.Colors.GREY_700

    @staticmethod
    def _cat_bg(cat: str) -> str:
        c = str(cat or "").strip().casefold()
        if c in BUENAS:
            return ft.Colors.GREEN_50
        if c in DEGRADADAS:
            return ft.Colors.AMBER_50
        return ft.Colors.GREY_100

    # ── Acciones ───────────────────────────────────────────────
    def _cambiar_categoria(self, frame_path: str, e):
        nueva = e.control.value
        if not nueva:
            return
        ok, error = self.controller.guardar_categoria(frame_path, nueva)
        if ok:
            self.frame_categories[
                os.path.normcase(os.path.abspath(frame_path))
            ] = nueva
            ui_helpers.show_snack_ok(
                self.page,
                I18n.t("validacion_estrellas.cat_actualizada").format(
                    archivo=os.path.basename(frame_path),
                    nueva_categoria=self._cat_label(nueva),
                ),
            )
            self._rebuild()
        else:
            ui_helpers.show_snack_warn(
                self.page,
                f"{I18n.t('validacion_estrellas.cat_error')}: {error}",
            )
            self.page.update()

    def _continuar(self, e):
        self.router.navigate("/tracking")

    # ── Construcción de controles ──────────────────────────────
    def _fila_frame(self, path: str, colors: dict) -> ft.Control:
        es_referencia = (
            AppState.reference_image_path
            and Path(path).resolve()
            == Path(AppState.reference_image_path).resolve()
        )
        # clave normalizada, igual que frame_categories
        clave = os.path.normcase(os.path.abspath(path))
        categoria = self.frame_categories.get(clave, "sin_clasificar")

        nombre = ft.Row(
            [
                ft.Icon(
                    ft.Icons.IMAGE,
                    color=self._cat_color(categoria),
                    size=18,
                ),
                ft.Column(
                    [
                        ft.Text(
                            Path(path).name,
                            size=13,
                            weight=ft.FontWeight.W_600,
                            color=colors["text_primary"],
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Container(
                            content=ft.Text(
                                self._cat_label(categoria),
                                size=10,
                                color=self._cat_color(categoria),
                                weight=ft.FontWeight.BOLD,
                            ),
                            bgcolor=self._cat_bg(categoria),
                            padding=ft.Padding.symmetric(
                                vertical=2, horizontal=8,
                            ),
                            border_radius=8,
                        ),
                    ],
                    spacing=3,
                    horizontal_alignment=ft.CrossAxisAlignment.START,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        dropdown = ft.Dropdown(
            value=categoria if categoria in CATEGORIAS_ELEGIBLES else None,
            options=[
                ft.dropdown.Option(cat)
                for cat in CATEGORIAS_ELEGIBLES
            ],
            width=160,
            text_size=12,
            dense=True,
            disabled=bool(es_referencia),
        )
        dropdown.on_change = lambda e, p=path: self._cambiar_categoria(p, e)

        fila = ft.Container(
            content=ft.Row(
                [
                    nombre,
                    ft.Container(expand=True),
                    dropdown,
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=8,
            padding=ft.Padding.symmetric(vertical=8, horizontal=14),
        )
        return fila

    def _rebuild(self):
        """Reconstruye lista y resumen tras un cambio de categoría."""
        if self._list_ref is not None:
            colors = get_colors(self.page)
            self._list_ref.controls = self._build_frames_list(colors)
            self._summary.value = self._build_summary_text(colors)
            try:
                self.page.update()
            except Exception:
                pass

    def _build_frames_list(self, colors: dict) -> list[ft.Control]:
        filas = [self._fila_frame(path, colors) for path in self.frames]
        return filas or [
            ft.Text(
                I18n.t("validacion_estrellas.sin_frames"),
                color=colors["text_secondary"],
                italic=True,
            ),
        ]

    def _build_summary_text(self, colors: dict) -> str:
        resumen = self.controller.resumen_categorias(self.frame_categories)
        return (
            f"{resumen['buenas']} {I18n.t('tracking.categoria_buenas').lower()}"
            f"  ·  {resumen['degradadas']} {I18n.t('tracking.categoria_malas').lower()}"
            f"  ·  {resumen['sin_clasificar']} "
            f"{I18n.t('validacion_estrellas.ninguna').lower()}"
            f"  ·  {len(self.frames)} {I18n.t('validacion_estrellas.total').lower()}"
        )

    # ── Render ─────────────────────────────────────────────────
    def _actualizar_plot(self):
        """Genera la gráfica de nodos del campo en segundo plano."""
        if self._plot_container is None:
            return
        self._plot_generation += 1
        generation = self._plot_generation

        def _gen():
            b64 = self.controller.get_field_graph_b64()
            if generation != self._plot_generation:
                return

            colors = get_colors(self.page)
            update_container = False
            if b64:
                src = f"data:image/png;base64,{b64}"
                if self._plot_viewer is None:
                    self._plot_image = ft.Image(
                        src=src,
                        width=1200,
                        height=850,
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
                    self._plot_container.content = self._plot_viewer
                    update_container = True
                else:
                    self._plot_image.src = src
                    self._plot_image.update()
            else:
                detalle = self.controller.get_field_error()
                self._plot_container.content = ft.Column(
                    [
                        ft.Icon(
                            ft.Icons.IMAGE_NOT_SUPPORTED,
                            color=ft.Colors.GREY_500,
                            size=36,
                        ),
                        ft.Text(
                            I18n.t("validacion_estrellas.mapa_error"),
                            color=colors["text_secondary"],
                            text_align=ft.TextAlign.CENTER,
                        ),
                        ft.Text(
                            detalle,
                            size=11,
                            color=ft.Colors.GREY_500,
                            selectable=True,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                )
                self._plot_viewer = None
                self._plot_image = None
                update_container = True

            try:
                if update_container:
                    self._plot_container.update()
            except Exception:
                pass

        self.page.run_thread(_gen)

    def render(self):
        colors = get_colors(self.page)
        validated = self.controller.is_field_validated()

        self._status = ft.Row(
            [
                ft.Icon(
                    ft.Icons.CHECK_CIRCLE if validated else ft.Icons.WARNING_AMBER,
                    color=ft.Colors.GREEN_700 if validated else ft.Colors.AMBER_700,
                    size=20,
                ),
                ft.Text(
                    I18n.t("validacion_estrellas.estado_listo")
                    if validated
                    else I18n.t("validacion_estrellas.estado_falta"),
                    color=colors["text_secondary"],
                    selectable=True,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self._summary = ft.Text(
            self._build_summary_text(colors),
            size=12,
            color=colors["text_secondary"],
            selectable=True,
        )

        self._list_ref = ft.Column(
            controls=self._build_frames_list(colors),
            spacing=8,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        self._btn_continue = ft.FilledButton(
            I18n.t("validacion_estrellas.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            disabled=not validated or not self.frames,
            on_click=self._continuar,
            style=ft.ButtonStyle(
                bgcolor=ft.Colors.TEAL_700,
                color=ft.Colors.WHITE,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
        )

        referencia = AppState.reference_image_path or ""
        study = AppState.selected_study_id

        self._plot_container = ft.Container(
            content=ft.Column(
                [
                    ft.ProgressRing(width=30, height=30),
                    ft.Text(
                        I18n.t("validacion_estrellas.mapa_cargando"),
                        size=12,
                        color=colors["text_secondary"],
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
            ),
            alignment=ft.Alignment(0, 0),
            bgcolor=colors["background"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
            padding=ft.Padding.all(10),
            expand=True,
        )

        content = ft.Column(
            expand=True,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Text(
                    I18n.t("validacion_estrellas.titulo"),
                    size=22,
                    weight=ft.FontWeight.BOLD,
                    color=colors["text_primary"],
                ),
                ft.Text(
                    I18n.t("validacion_estrellas.estado_estudio").format(
                        id=study,
                        reference=Path(referencia).name
                        if referencia
                        else I18n.t("tracking.sin_referencia"),
                    )
                    + "  ·  "
                    + I18n.t("validacion_estrellas.descripcion"),
                    color=colors["text_secondary"],
                    selectable=True,
                ),
                self._status,
                self._summary,
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text(
                                    I18n.t("validacion_estrellas.frames_titulo"),
                                    size=14,
                                    weight=ft.FontWeight.W_600,
                                    color=colors["text_primary"],
                                ),
                                ft.Container(
                                    content=self._list_ref,
                                    bgcolor=colors["background"],
                                    border=ft.Border.all(
                                        1, colors["panel_border"]),
                                    border_radius=10,
                                    padding=ft.Padding.all(10),
                                    expand=True,
                                ),
                            ],
                            spacing=6,
                            expand=2,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    I18n.t(
                                        "validacion_estrellas.graph_title"
                                    ).format(
                                        count=self.controller.K_VECINOS
                                    ),
                                    size=14,
                                    weight=ft.FontWeight.W_600,
                                    color=colors["text_primary"],
                                ),
                                self._plot_container,
                            ],
                            spacing=6,
                            expand=3,
                        ),
                    ],
                    spacing=14,
                    expand=True,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                ft.Row(
                    [
                        ft.OutlinedButton(
                            I18n.t("validacion_estrellas.volver"),
                            icon=ft.Icons.ARROW_BACK,
                            on_click=lambda e: self.router.navigate(
                                "/seleccion_estrellas"
                            ),
                        ),
                        ft.Container(expand=True),
                        self._btn_continue,
                    ],
                    spacing=10,
                ),
            ],
        )
        # Gráfica del campo en segundo plano (carga FITS + render)
        self.page.run_thread(self._actualizar_plot)
        return MainLayout(page=self.page, content=content, router=self.router)
