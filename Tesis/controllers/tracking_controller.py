import base64
import logging
import os

from core.state import AppState
from services.tracking_service import TrackingService

logger = logging.getLogger(__name__)


class TrackingController:
    @staticmethod
    def _curve_subtitle() -> str | None:
        return TrackingService.curve_subtitle(
            AppState.reference_image_path,
            len(AppState.selected_reference_ids or []),
        )

    @staticmethod
    def _build_curve_png(rows: list[dict], output_dir: str, subtitle: str | None) -> dict:
        """PNG de la curva de luz para mostrar en la app (base64) y guardar en disco.

        Si falla no se interrumpe el tracking: la app simplemente no muestra la imagen.
        """
        out = {"plot_png": None, "plot_png_path": None}
        try:
            png = TrackingService.curve_png_bytes(
                rows, AppState.selected_study_id, subtitle=subtitle
            )
            os.makedirs(output_dir, exist_ok=True)
            png_path = os.path.join(output_dir, "curva_de_luz.png")
            with open(png_path, "wb") as handle:
                handle.write(png)
            out["plot_png"] = base64.b64encode(png).decode("ascii")
            out["plot_png_path"] = png_path
        except Exception:
            logger.exception("No se pudo generar el PNG de la curva de luz")
        return out

    @staticmethod
    def _build_differential_png(
        rows: list[dict],
        measurements: list[dict],
        output_dir: str,
        subtitle: str | None,
    ) -> dict:
        """PNG de la curva diferencial de dos paneles (base64 y archivo en disco).

        El panel superior es la curva diferencial; el inferior, la estabilidad
        de la estrella de estudio y de las referencias. Si falla, el tracking
        continúa y la vista simplemente no muestra el panel.
        """
        out = {"diff_png": None, "diff_png_path": None}
        try:
            png = TrackingService.differential_png_bytes(
                rows, measurements, AppState.selected_study_id, subtitle=subtitle
            )
            os.makedirs(output_dir, exist_ok=True)
            png_path = os.path.join(output_dir, "curva_luz_diferencial.png")
            with open(png_path, "wb") as handle:
                handle.write(png)
            out["diff_png"] = base64.b64encode(png).decode("ascii")
            out["diff_png_path"] = png_path
        except Exception:
            logger.exception("No se pudo generar la curva de luz diferencial")
        return out

    def get_frames(self) -> list[str]:
        if not AppState.field_validated:
            return []
        return TrackingService.list_frames(
            AppState.shared_text or "",
            AppState.reference_image_path or "",
        )

    def get_frame_categories(self, frame_paths: list[str]) -> dict[str, str]:
        return TrackingService.frame_categories(
            AppState.shared_text or "", frame_paths
        )

    def run_tracking(self, frame_paths: list[str]) -> dict:
        if not AppState.field_validated:
            raise ValueError("Primero valida el campo de estrellas")
        if not AppState.field_catalog_path or not os.path.isfile(AppState.field_catalog_path):
            raise FileNotFoundError("No se encuentra el catálogo fotométrico validado")
        if not AppState.reference_image_path:
            raise ValueError("No hay una imagen de referencia validada")

        service = TrackingService(
            AppState.shared_text or "",
            AppState.field_catalog_path,
            AppState.reference_image_path,
            sorted(AppState.selected_reference_ids or set()),
            AppState.selected_study_id,
        )
        frame_categories = service.frame_categories(
            AppState.shared_text or "", frame_paths
        )
        rows = service.run(frame_paths, frame_categories)
        output_dir = os.path.join(AppState.shared_text or "", "astrometry_output", "tracking")
        subtitle = self._curve_subtitle()
        html_path = service.export_html(
            rows, output_dir, AppState.selected_study_id, subtitle=subtitle
        )
        curve = self._build_curve_png(rows, output_dir, subtitle)
        series_measurements = [
            row for row in service.measurement_rows
            if row.get("is_study") or row.get("is_reference")
        ]
        differential = self._build_differential_png(
            rows, series_measurements, output_dir, subtitle
        )
        csv_path = service.export_csv(rows, output_dir)
        measurements_csv_path = service.export_measurements_csv(
            service.measurement_rows, output_dir
        )
        field_model = service.field_model
        if field_model is None:
            raise RuntimeError("El servicio no generó el modelo del campo para el informe")
        selected_stars = [
            {
                "id": star.id,
                "role": star.rol,
                "x": star.x,
                "y": star.y,
                "ra": star.ra,
                "dec": star.dec,
                "mag": star.mag,
                "fwhm": star.fwhm,
            }
            for star in field_model.stars.values()
            if star.rol in {"estudio", "referencia"}
        ]
        report_metadata = {
            "reference_path": AppState.reference_image_path,
            "selected_stars": selected_stars,
            "n_total": field_model.n_total,
            "fwhm_catalog": field_model.fwhm_medio,
            "fwhm_catalog_std": field_model.fwhm_std,
            "fwhm_reference": service.fwhm_ref_seeing,
            "reference_shape": field_model.reference_shape,
        }
        result = {
            "rows": rows,
            "html_path": html_path,
            "plot_png": curve["plot_png"],            # base64, para la app
            "plot_png_path": curve["plot_png_path"],  # archivo en disco
            "diff_png": differential["diff_png"],            # base64, para la app
            "diff_png_path": differential["diff_png_path"],  # archivo en disco
            "series_measurements": series_measurements,     # panel de estabilidad
            "csv_path": csv_path,
            "measurements_csv_path": measurements_csv_path,
            "output_dir": output_dir,
            "report_metadata": report_metadata,
        }
        AppState.tracking_result = result
        return result

    def build_pdf(self) -> bytes:
        result = AppState.tracking_result or {}
        rows = result.get("rows", [])
        if not rows:
            raise ValueError("Ejecuta el tracking antes de generar el informe")
        return TrackingService.build_pdf(
            rows,
            AppState.selected_study_id,
            result.get("report_metadata"),
            measurements=result.get("series_measurements"),
        )