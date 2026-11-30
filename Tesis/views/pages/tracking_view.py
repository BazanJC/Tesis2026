import asyncio
import gc
import math
import os
from pathlib import Path
from statistics import mean, median, pstdev

import flet as ft

from configs.theme import Sizes, get_colors
from controllers.tracking_controller import TrackingController
from core.i18n import I18n
from core.state import AppState
from core import ui_helpers
from views.layouts.main_layout import MainLayout


class TrackingView:
    def __init__(self, page, router):
        self.page = page
        self.router = router
        self.controller = TrackingController()
        self.frames = self.controller.get_frames()
        self.frame_categories = self.controller.get_frame_categories(self.frames)
        self._checks = []
        self._status = None
        self._progress = None
        self._table = None
        self._btn_run = None
        self._btn_plot = None
        self._btn_pdf = None
        self._btn_csv = None
        self._btn_measurements_csv = None
        self._summary = None
        self._field_info = None
        self._plot_panel = None
        self._plot_chart_box = None
        self._diff_panel = None
        self._diff_chart_box = None
        self._frames_list = None
        self._empty_results = None
        self._results_panel = None
        self._btn_exit = None
        self._exit_dialog = None
        self._tracking_running = False

    @staticmethod
    def _quality_style(category: str | None):
        normalized = str(category or "").strip().casefold()
        if normalized in {"buenas", "buena", "good", "good_frames"}:
            return (
                I18n.t("tracking.categoria_buenas"),
                ft.Colors.GREEN_800,
                ft.Colors.GREEN_50,
            )
        if normalized in {
            "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
            "blurred", "bad", "poor",
        }:
            return (
                I18n.t("tracking.categoria_malas"),
                ft.Colors.AMBER_900,
                ft.Colors.AMBER_50,
            )
        return (
            I18n.t("tracking.categoria_sin_clasificar"),
            ft.Colors.BLUE_GREY_700,
            ft.Colors.BLUE_GREY_50,
        )

    @staticmethod
    def _format_tracking_status(status: str) -> str:
        if status == "No procesado":
            return I18n.t("tracking.estado_no_procesado")
        if status.startswith("Error procesando el frame: "):
            return I18n.t("tracking.estado_error_frame").format(
                error=status.removeprefix("Error procesando el frame: ")
            )
        if status.startswith("Registro fallido"):
            return I18n.t("tracking.estado_registro_fallido")
        if status.startswith("OK ("):
            state, _, details = status[4:].partition(")")
            state_key = "tracking.estado_" + state.strip().casefold()
            translated_state = I18n.translations.get("tracking", {}).get(
                state_key.rsplit(".", 1)[-1], state
            )
            result = I18n.t("tracking.estado_ok").format(state=translated_state)
            details_map = {
                "fotometría estimada en frame borroso": "status_fotometria_estimada",
                "registro degradado": "status_registro_degradado",
                "incertidumbre elevada": "status_incertidumbre_elevada",
            }
            for detail in details.split(";"):
                key = details_map.get(detail.strip())
                if key:
                    result += " · " + I18n.t(f"tracking.{key}")
            return result
        if " (sin asociación fiable)" in status:
            state = status.split(" ", 1)[0].casefold()
            return I18n.t("tracking.estado_sin_asociacion").format(
                state=I18n.t(f"tracking.estado_{state}")
            )
        if status.endswith(" (S/R o referencias insuficientes)"):
            state = status.split(";", 1)[0].casefold()
            return I18n.t("tracking.estado_fuera_curva").format(
                state=I18n.t(f"tracking.estado_{state}")
            )
        return status

    @staticmethod
    def _format_field_info(report_metadata: dict) -> str:
        target = next(
            (
                star for star in report_metadata.get("selected_stars", [])
                if star.get("role") == "estudio"
            ),
            {},
        )

        def coordinate(value):
            if isinstance(value, (int, float)) and math.isfinite(value):
                return f"{value:.6f}°"
            return I18n.t("tracking.no_disponible")

        def fwhm(value):
            if isinstance(value, (int, float)) and math.isfinite(value):
                return f"{value:.2f} px"
            return I18n.t("tracking.no_disponible")

        return I18n.t("tracking.info_campo").format(
            id=target.get("id", "—"),
            ra=coordinate(target.get("ra")),
            dec=coordinate(target.get("dec")),
            catalog_fwhm=fwhm(report_metadata.get("fwhm_catalog")),
            reference_fwhm=fwhm(report_metadata.get("fwhm_reference")),
            count=report_metadata.get("n_total", "—"),
        )

    @staticmethod
    def _format_results_summary(rows: list[dict]) -> str:
        valid = [
            row for row in rows
            if isinstance(row.get("mag"), (int, float))
            and math.isfinite(row["mag"])
        ]
        if not valid:
            return I18n.t("tracking.sin_mediciones").format(count=len(rows))

        magnitudes = [float(row["mag"]) for row in valid]
        errors = [
            float(row["mag_error"])
            for row in valid
            if isinstance(row.get("mag_error"), (int, float))
            and math.isfinite(row["mag_error"])
        ]
        summary = I18n.t("tracking.resumen_base").format(
            valid=len(valid),
            total=len(rows),
            mean=mean(magnitudes),
            scatter=pstdev(magnitudes),
            amplitude=max(magnitudes) - min(magnitudes),
        )
        if errors:
            summary += " · " + I18n.t("tracking.resumen_error").format(
                value=median(errors)
            )

        transmissions = [
            float(row["transmission"])
            for row in valid
            if isinstance(row.get("transmission"), (int, float))
            and math.isfinite(row["transmission"])
        ]
        if transmissions:
            summary += " · " + I18n.t("tracking.resumen_transmision").format(
                value=median(transmissions)
            )

        mjds = [
            float(row["mjd"])
            for row in valid
            if isinstance(row.get("mjd"), (int, float))
            and math.isfinite(row["mjd"])
        ]
        if len(mjds) == len(valid) and len(mjds) > 1:
            summary += " · " + I18n.t("tracking.resumen_cobertura").format(
                days=max(mjds) - min(mjds)
            )
        good_count = sum(
            str(row.get("category") or "").strip().casefold()
            in {"buenas", "buena", "good", "good_frames"}
            and row.get("mag") is not None
            for row in rows
        )
        poor_count = sum(
            str(row.get("category") or "").strip().casefold()
            in {
                "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
                "blurred", "bad", "poor",
            }
            and row.get("mag") is not None
            for row in rows
        )
        fwhm_values = [
            row["fwhm"] for row in rows
            if isinstance(row.get("fwhm"), (int, float))
            and math.isfinite(row["fwhm"])
        ]
        if fwhm_values:
            summary += " · " + I18n.t("tracking.resumen_fwhm").format(
                value=median(fwhm_values)
            )
        summary += " · " + I18n.t("tracking.resumen_buenos").format(
            count=good_count
        )
        summary += " · " + I18n.t("tracking.resumen_malos").format(
            count=poor_count
        )
        return summary

    @staticmethod
    def _render_plot_png(rows: list[dict]) -> str | None:
        """Respaldo: PNG (base64) con matplotlib si el controlador no lo entregó.

        No usa Kaleido ni Chrome. Bloqueante: llamar desde un hilo.
        """
        from services import light_curve_plot

        png = light_curve_plot.render_png(rows)
        return light_curve_plot.png_to_base64(png) if png else None

    async def _show_light_curve(self, rows: list[dict], result: dict) -> bool:
        """Dibuja la curva dentro de la app. Devuelve True si hay algo que mostrar."""
        plot_png = result.get("plot_png")  # base64, generado por el controlador
        if not plot_png:
            try:
                plot_png = await asyncio.to_thread(self._render_plot_png, rows)
            except Exception as exc:
                self._plot_chart_box.content = ft.Text(
                    f"No se pudo dibujar la curva de luz: {exc}",
                    color=ft.Colors.RED_700,
                    selectable=True,
                )
                return True
        if not plot_png:
            self._plot_chart_box.content = None
            return False

        self._plot_chart_box.content = ft.Image(
            src=plot_png,
            fit=ft.BoxFit.CONTAIN,
            error_content=ft.Text(I18n.t("tracking.imagen_error")),
        )
        return True

    async def _show_differential_panel(self, result: dict) -> bool:
        """Coloca el PNG de la curva diferencial. Devuelve True si hay imagen."""
        diff_png = result.get("diff_png")
        if not diff_png:
            self._diff_chart_box.content = None
            return False

        self._diff_chart_box.content = ft.Image(
            src=diff_png,
            fit=ft.BoxFit.CONTAIN,
            error_content=ft.Text(I18n.t("tracking.imagen_error")),
        )
        return True

    def _snack(self, message: str, color):
        ui_helpers.show_snack(self.page, message, bgcolor=color)

    def _select_all_frames(self, event):
        self._set_all_frames(True)

    def _clear_frames(self, event):
        self._set_all_frames(False)

    async def _run_tracking(self, event):
        selected = [check.data for check in self._checks if check.value]
        if not selected:
            self._snack(
                I18n.t("tracking.seleccionar_frame"), ft.Colors.AMBER_800
            )
            return

        self._tracking_running = True
        self._btn_run.disabled = True
        self._btn_exit.disabled = True
        self._progress.visible = True
        self._empty_results.visible = False
        self._results_panel.visible = False
        self._diff_panel.visible = False
        self._status.value = I18n.t("tracking.procesando")
        self.page.update()
        try:
            result = await asyncio.to_thread(self.controller.run_tracking, selected)
            rows = result["rows"]
            self._table.rows = [
                ft.DataRow(cells=[
                    ft.DataCell(ft.Text(row["frame"])),
                    ft.DataCell(
                        ft.Container(
                            content=ft.Text(
                                self._quality_style(row.get("category"))[0],
                                size=11,
                                weight=ft.FontWeight.BOLD,
                                color=self._quality_style(row.get("category"))[1],
                            ),
                            bgcolor=self._quality_style(row.get("category"))[2],
                            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                            border_radius=8,
                        )
                    ),
                    ft.DataCell(ft.Text(f"{row['mjd']:.5f}" if row["mjd"] is not None else "-")),
                    ft.DataCell(ft.Text(f"{row['mag']:.4f}" if row["mag"] is not None else "-")),
                    ft.DataCell(ft.Text(f"{row['mag_error']:.4f}" if row["mag_error"] is not None else "-")),
                    ft.DataCell(ft.Text(f"{row['transmission']:.4f}" if row.get("transmission") is not None else "-")),
                    ft.DataCell(ft.Text(f"{row['snr']:.1f}" if row.get("snr") is not None else "-")),
                    ft.DataCell(ft.Text(str(row["n_refs"]))),
                    ft.DataCell(ft.Text(f"{row['n_detected']}/{row['n_field_stars']}")),
                    ft.DataCell(ft.Text(f"{row['fwhm']:.2f}" if row.get("fwhm") is not None else "-")),
                    ft.DataCell(ft.Text(
                            self._format_tracking_status(row["status"]),
                            color=(
                                ft.Colors.RED_700
                                if not row["status"].startswith("OK")
                                else self._quality_style(row.get("category"))[1]
                                if str(row.get("category") or "").strip().casefold()
                                not in {"buenas", "buena", "good", "good_frames"}
                                else ft.Colors.GREEN_700
                            ),
                    )),
                ])
                for row in rows
            ]
            successful = sum(row["mag"] is not None for row in rows)
            failed = len(rows) - successful
            self._status.value = I18n.t("tracking.resumen_final").format(
                successful=successful, total=len(rows)
            )
            if failed:
                self._status.value += " " + I18n.t(
                    "tracking.resumen_fallidos"
                ).format(failed=failed)
            self._status.color = (
                ft.Colors.AMBER_800 if failed else ft.Colors.GREEN_700)
            self._btn_plot.disabled = not result.get("html_path")
            self._btn_pdf.disabled = successful == 0
            self._btn_csv.disabled = not rows
            self._btn_measurements_csv.disabled = not result.get(
                "measurements_csv_path"
            )
            self._summary.value = self._format_results_summary(rows)
            self._field_info.value = self._format_field_info(
                result.get("report_metadata", {})
            )
            self._plot_panel.visible = await self._show_light_curve(rows, result)
            self._diff_panel.visible = await self._show_differential_panel(result)
            self._empty_results.visible = False
            self._results_panel.visible = True

            self._snack(I18n.t("tracking.completado"), ft.Colors.GREEN_700)
        except Exception as exc:
            self._status.value = I18n.t("tracking.error_tracking").format(
                error=exc
            )
            self._empty_results.visible = True
            self._snack(str(exc), ft.Colors.RED_700)
        finally:
            self._tracking_running = False
            self._progress.visible = False
            self._btn_run.disabled = False
            self._btn_exit.disabled = False
            self.page.update()

    async def _close_application(self):
        if self._tracking_running:
            self._snack(
                I18n.t("tracking.cierre_memoria_activa"),
                ft.Colors.AMBER_800,
            )
            return

        try:
            released = await asyncio.to_thread(AppState.liberar_clasificador)
            if not released:
                self._snack(
                    I18n.t("tracking.cierre_memoria_activa"),
                    ft.Colors.AMBER_800,
                )
                return

            AppState.reset_field_state()
            self._checks.clear()
            self.frames.clear()
            if self._table is not None:
                self._table.rows.clear()
            if self._plot_chart_box is not None:
                self._plot_chart_box.content = None
            if self._diff_chart_box is not None:
                self._diff_chart_box.content = None
            self._summary = None
            self._field_info = None
            await asyncio.to_thread(gc.collect)
            await self.page.window.close()
        except Exception as exc:
            self._snack(
                I18n.t("tracking.error_tracking").format(error=exc),
                ft.Colors.RED_700,
            )

    def _request_exit(self, event):
        if self._exit_dialog is not None:
            ui_helpers.open_dialog(self.page, self._exit_dialog)

    def _cancel_exit(self, event):
        if self._exit_dialog is not None:
            ui_helpers.pop_dialog(self.page, self._exit_dialog)

    async def _confirm_exit(self, event):
        if self._exit_dialog is not None:
            ui_helpers.pop_dialog(self.page, self._exit_dialog)
        await self._close_application()

    async def _open_plot(self, event):
        result = AppState.tracking_result or {}
        path = result.get("html_path")
        if not path or not Path(path).is_file():
            self._snack(
                I18n.t("tracking.curva_no_encontrada"),
                ft.Colors.RED_700,
            )
            return

        try:
            await ft.UrlLauncher().launch_url(Path(path).resolve().as_uri())
        except Exception as exc:
            self._snack(
                I18n.t("tracking.curva_no_abierta").format(error=exc),
                ft.Colors.RED_700,
            )

    async def _download_pdf(self, event):
        try:
            pdf_data = await asyncio.to_thread(self.controller.build_pdf)
            destination = await ft.FilePicker().save_file(
                dialog_title=I18n.t("tracking.guardar_informe"),
                file_name="informe_tracking.pdf",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pdf"],
                src_bytes=pdf_data,
            )
            if destination:
                self._snack(
                    I18n.t("tracking.pdf_guardado").format(path=destination),
                    ft.Colors.GREEN_700,
                )
        except Exception as exc:
            self._snack(
                I18n.t("tracking.pdf_error").format(error=exc),
                ft.Colors.RED_700,
            )

    async def _download_csv(self, event):
        try:
            result = AppState.tracking_result or {}
            path = result.get("csv_path")
            if not path or not Path(path).is_file():
                raise FileNotFoundError(I18n.t("tracking.csv_no_encontrado"))
            csv_data = await asyncio.to_thread(Path(path).read_bytes)
            destination = await ft.FilePicker().save_file(
                dialog_title=I18n.t("tracking.guardar_resultados"),
                file_name="resultados_tracking.csv",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["csv"],
                src_bytes=csv_data,
            )
            if destination:
                self._snack(
                    I18n.t("tracking.csv_guardado").format(path=destination),
                    ft.Colors.GREEN_700,
                )
        except Exception as exc:
            self._snack(
                I18n.t("tracking.csv_error").format(error=exc),
                ft.Colors.RED_700,
            )

    async def _download_measurements_csv(self, event):
        try:
            result = AppState.tracking_result or {}
            path = result.get("measurements_csv_path")
            if not path or not Path(path).is_file():
                raise FileNotFoundError(
                    I18n.t("tracking.csv_detallado_no_encontrado")
                )
            csv_data = await asyncio.to_thread(Path(path).read_bytes)
            destination = await ft.FilePicker().save_file(
                dialog_title=I18n.t("tracking.guardar_mediciones"),
                file_name="mediciones_estrellas_tracking.csv",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["csv"],
                src_bytes=csv_data,
            )
            if destination:
                self._snack(
                    I18n.t("tracking.mediciones_guardadas").format(
                        path=destination
                    ),
                    ft.Colors.GREEN_700,
                )
        except Exception as exc:
            self._snack(
                I18n.t("tracking.mediciones_error").format(error=exc),
                ft.Colors.RED_700,
            )

    def _build_frame_check(self, path: str, checked: bool) -> ft.Checkbox:
        """Un checkbox del listado de frames, con su categoría y la referencia."""
        is_reference = Path(path).resolve() == Path(
            AppState.reference_image_path or ""
        ).resolve()
        category = self.frame_categories.get(
            os.path.normcase(os.path.abspath(path)), "sin_clasificar"
        )
        return ft.Checkbox(
            label=(
                f"[{self._quality_style(category)[0]}] {Path(path).name}"
                + (
                    f" ({I18n.t('tracking.frame_referencia')})"
                    if is_reference
                    else ""
                )
            ),
            value=checked or is_reference,
            disabled=is_reference,
            data=path,
        )

    def _set_all_frames(self, checked: bool) -> None:
        """Marca o desmarca todos los frames reconstruyendo el listado.

        La lista es virtualizada (``build_controls_on_demand``), así que solo
        los frames visibles existen en el cliente. Reconstruir los controles
        evita depender de actualizaciones sobre elementos aún no montados.
        """
        self._checks = [
            self._build_frame_check(path, checked)
            for path in self.frames
        ]
        if self._frames_list is not None:
            self._frames_list.controls = self._checks
        self.page.update()

    def render(self):
        colors = get_colors(self.page)
        validated = bool(AppState.field_validated)
        reference_path = AppState.reference_image_path or ""
        self._checks = []

        if self.frames:
            self._checks = [
                self._build_frame_check(path, True) for path in self.frames
            ]
            self._frames_list = ft.ListView(
                controls=self._checks,
                spacing=0,
                height=320,
                build_controls_on_demand=True,
            )
            frames_content = self._frames_list
        else:
            self._frames_list = None
            frames_content = ft.Text(
                I18n.t("tracking.no_frames"),
                color=colors["text_secondary"],
            )

        self._status = ft.Text(
            I18n.t("tracking.campo_validado")
            if validated
            else I18n.t("tracking.validar_primero"),
            color=colors["text_secondary"],
            selectable=True,
        )
        self._progress = ft.ProgressBar(visible=False, color=colors["accent"] if "accent" in colors else ft.Colors.TEAL)
        self._table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text(I18n.t("tracking.frame"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.categoria"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.mjd"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.mag_diferencial"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.error"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.transmision"))),
                ft.DataColumn(ft.Text("S/N")),
                ft.DataColumn(ft.Text(I18n.t("tracking.referencias_corto"))),
                ft.DataColumn(ft.Text(I18n.t("tracking.detectadas"))),
                ft.DataColumn(ft.Text("FWHM")),
                ft.DataColumn(ft.Text(I18n.t("tracking.estado"))),
            ],
            rows=[],
            column_spacing=18,
            heading_row_height=42,
            data_row_min_height=42,
        )
        self._summary = ft.Text(
            I18n.t("tracking.sin_estadisticas"),
            color=colors["text_secondary"],
            selectable=True,
        )
        self._field_info = ft.Text(
            I18n.t("tracking.sin_datos_campo"),
            color=colors["text_secondary"],
            selectable=True,
        )
        
        self._plot_chart_box = ft.Container(
            height=500,
            bgcolor=ft.Colors.WHITE,
            alignment=ft.Alignment(0, 0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
            padding=ft.Padding.all(4),
        )
        plot_header = ft.Row(
            [
                ft.Icon(
                    ft.Icons.SHOW_CHART,
                    color=colors["primary"],
                    size=30,
                ),
                ft.Column(
                    [
                        ft.Text(
                            I18n.t("tracking.curva_titulo"),
                            size=17,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"],
                        ),
                        ft.Text(
                            I18n.t("tracking.curva_ayuda"),
                            size=12,
                            color=colors["text_secondary"],
                        ),
                    ],
                    spacing=4,
                    expand=True,
                ),
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self._plot_panel = ft.Container(
            content=ft.Column([plot_header, self._plot_chart_box], spacing=12),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=Sizes.CARD_RADIUS,
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            visible=False,
        )

        self._diff_chart_box = ft.Container(
            height=720,
            bgcolor=ft.Colors.WHITE,
            alignment=ft.Alignment(0, 0),
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=10,
            padding=ft.Padding.all(4),
        )
        diff_header = ft.Row(
            [
                ft.Icon(
                    ft.Icons.INSIGHTS,
                    color=colors["primary"],
                    size=30,
                ),
                ft.Column(
                    [
                        ft.Text(
                            I18n.t("tracking.diff_titulo"),
                            size=17,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"],
                        ),
                        ft.Text(
                            I18n.t("tracking.diff_ayuda"),
                            size=12,
                            color=colors["text_secondary"],
                        ),
                    ],
                    spacing=4,
                    expand=True,
                ),
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self._diff_panel = ft.Container(
            content=ft.Column([diff_header, self._diff_chart_box], spacing=12),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=Sizes.CARD_RADIUS,
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            visible=False,
        )

        self._btn_run = ft.FilledButton(
            I18n.t("tracking.ejecutar"),
            icon=ft.Icons.TRACK_CHANGES,
            disabled=not validated or not self.frames,
            on_click=self._run_tracking,
        )
        self._btn_plot = ft.OutlinedButton(
            I18n.t("tracking.abrir_curva"),
            icon=ft.Icons.OPEN_IN_BROWSER,
            disabled=True,
            on_click=self._open_plot,
        )
        self._btn_pdf = ft.OutlinedButton(
            I18n.t("tracking.descargar_pdf"),
            icon=ft.Icons.PICTURE_AS_PDF,
            disabled=True,
            on_click=self._download_pdf,
        )
        self._btn_csv = ft.OutlinedButton(
            I18n.t("tracking.descargar_csv"),
            icon=ft.Icons.DOWNLOAD,
            disabled=True,
            on_click=self._download_csv,
        )
        self._btn_measurements_csv = ft.OutlinedButton(
            I18n.t("tracking.csv_estrella"),
            icon=ft.Icons.DOWNLOAD,
            disabled=True,
            on_click=self._download_measurements_csv,
        )

        frames_panel = ft.Container(
            content=ft.Column([
                ft.Row(
                    [
                        ft.Text(
                            I18n.t("tracking.frames_campo"),
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"],
                        ),
                        ft.Container(expand=True),
                        ft.Text(
                            I18n.t("tracking.frames_contador").format(
                                count=len(self.frames)
                            ),
                            size=12,
                            color=colors["text_secondary"],
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Divider(color=colors["panel_border"]),
                ft.Row(
                    [
                        ft.TextButton(
                            I18n.t("tracking.seleccionar_todos"),
                            icon=ft.Icons.SELECT_ALL,
                            on_click=self._select_all_frames,
                            disabled=not self.frames,
                        ),
                        ft.TextButton(
                            I18n.t("tracking.quitar_seleccion"),
                            icon=ft.Icons.CLEAR_ALL,
                            on_click=self._clear_frames,
                            disabled=not self.frames,
                        ),
                    ],
                    spacing=4,
                ),
                frames_content,
            ], spacing=6),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=Sizes.CARD_RADIUS,
        )
        output_panel = ft.Container(
            content=ft.Column([
                ft.Text(
                    I18n.t("tracking.resultado"),
                    weight=ft.FontWeight.BOLD,
                    color=colors["text_primary"],
                ),
                ft.Row(
                    [
                        self._btn_plot,
                        self._btn_pdf,
                        self._btn_csv,
                        self._btn_measurements_csv,
                    ],
                    wrap=True,
                    spacing=8,
                    run_spacing=8,
                ),
                ft.Divider(color=colors["panel_border"]),
                self._field_info,
                self._summary,
                self._plot_panel,  # Solo aparecerá cuando _plot_panel.visible sea True
                ft.Column(
                    [ft.Row([self._table], scroll=ft.ScrollMode.AUTO)],
                    height=360,
                    scroll=ft.ScrollMode.AUTO,
                ),
            ], spacing=8),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=Sizes.CARD_RADIUS,
            visible=False,
        )
        self._results_panel = output_panel
        self._empty_results = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        ft.Icons.INFO_OUTLINE,
                        color=colors["text_secondary"],
                        size=24,
                    ),
                    ft.Column(
                        [
                            ft.Text(
                                I18n.t("tracking.sin_resultados_titulo"),
                                weight=ft.FontWeight.BOLD,
                                color=colors["text_primary"],
                            ),
                            ft.Text(
                                I18n.t("tracking.sin_resultados"),
                                color=colors["text_secondary"],
                            ),
                        ],
                        spacing=3,
                        expand=True,
                    ),
                ],
                spacing=12,
            ),
            padding=ft.Padding.all(16),
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            border_radius=Sizes.CARD_RADIUS,
        )

        self._btn_exit = ft.OutlinedButton(
            I18n.t("tracking.cerrar_aplicacion"),
            icon=ft.Icons.POWER_SETTINGS_NEW,
            style=ft.ButtonStyle(
                color=ft.Colors.RED_700,
                side=ft.BorderSide(1, ft.Colors.RED_400),
            ),
            on_click=self._request_exit,
        )
        self._exit_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(I18n.t("tracking.confirmar_cierre")),
            content=ft.Text(I18n.t("tracking.confirmar_cierre_detalle")),
            actions_alignment=ft.MainAxisAlignment.END,
            actions=[
                ft.TextButton(
                    I18n.t("tracking.cancelar_cierre"),
                    on_click=self._cancel_exit,
                ),
                ft.FilledButton(
                    I18n.t("tracking.confirmar_cierre"),
                    icon=ft.Icons.POWER_SETTINGS_NEW,
                    on_click=self._confirm_exit,
                    style=ft.ButtonStyle(
                        bgcolor=ft.Colors.RED_700,
                        color=ft.Colors.WHITE,
                    ),
                ),
            ],
        )
        # Flet 1.x: dialogs vía page.show_dialog, no page.overlay

        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Text(
                    I18n.t("tracking.titulo"),
                    size=22,
                    weight=ft.FontWeight.BOLD,
                    color=colors["text_primary"],
                ),
                ft.Text(
                    I18n.t("tracking.estudio").format(
                        id=AppState.selected_study_id,
                        references=len(AppState.selected_reference_ids),
                        reference=Path(reference_path).name
                        if reference_path
                        else I18n.t("tracking.sin_referencia"),
                    ),
                    color=colors["text_secondary"],
                    selectable=True,
                ),
                frames_panel,
                ft.Row([self._btn_run, self._progress], spacing=16),
                self._status,
                self._empty_results,
                output_panel,
                self._diff_panel,
                ft.Row(
                    [
                        ft.OutlinedButton(
                            I18n.t("tracking.volver"),
                            icon=ft.Icons.ARROW_BACK,
                            on_click=lambda e: self.router.navigate(
                                "/validacion_estrellas"
                            ),
                        ),
                        ft.Container(expand=True),
                        self._btn_exit,
                    ],
                    spacing=10,
                ),
            ],
        )
        return MainLayout(page=self.page, content=content, router=self.router)