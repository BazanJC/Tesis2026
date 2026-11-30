import flet as ft

from core import ui_helpers
import os
import concurrent.futures
from services.fits_processor import FitsProcessor


class FitsViewer:
    """Visualizador FITS con diálogo de detalle por apertura."""

    def __init__(self, page, fits_processor: FitsProcessor,
                 on_image_selected=None, on_category_changed=None):
        self.page                = page
        self.fits_processor      = fits_processor
        self.on_image_selected   = on_image_selected
        self.on_category_changed = on_category_changed
        self.current_file        = None
        self.current_category    = None
        self.folder_path         = None
        self.temp_image_path     = None
        self.temp_grayscale_path = None
        self.contrast_level      = 1.0

        # Referencias a widgets del dialog
        self.category_text      = None
        self.contrast_info_text = None
        self.image_container    = None
        self.gray_container     = None
        self.vista_color        = None
        self.vista_grises       = None

        # ── Diálogo por apertura ──────────────────────────────
        # Flet 1.x: cada apertura crea una instancia nueva montada con
        # page.show_dialog() y desmontada por su ciclo de dismiss.
        # Reusar la instancia puede chocar con la ventana del async
        # dismiss y provocar "Dialog is already opened".
        self._dialog_content = ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=10,
            height=850,
            width=980,
        )
        self._dialog = None

    def _build_dialog(self) -> ft.AlertDialog:
        """Crea una instancia nueva del diálogo de detalle."""
        return ft.AlertDialog(
            modal=True,
            content=ft.Container(content=self._dialog_content),
            actions=[
                ft.TextButton(
                    "Cerrar",
                    style=ft.ButtonStyle(
                        color=ft.Colors.BLUE_700,
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                    on_click=self._on_cerrar,
                )
            ],
            actions_alignment=ft.MainAxisAlignment.END,
            shape=ft.RoundedRectangleBorder(radius=15),
        )

    def set_folder_path(self, path: str):
        self.folder_path = path

    # ── Colores e íconos ──────────────────────────────────────
    def _cat_color(self, cat: str):
        c = (cat or "").lower()
        if c == "buenas":              return ft.Colors.GREEN_700
        if c in ("malas", "borrosas"): return ft.Colors.RED_700
        if c == "sin_estrellas":       return ft.Colors.AMBER_700
        return ft.Colors.GREY_700

    def _cat_bg(self, cat: str):
        c = (cat or "").lower()
        if c == "buenas":              return ft.Colors.GREEN_50
        if c in ("malas", "borrosas"): return ft.Colors.RED_50
        if c == "sin_estrellas":       return ft.Colors.AMBER_50
        return ft.Colors.GREY_100

    def _cat_icon(self, cat: str):
        c = (cat or "").lower()
        if c == "buenas":              return ft.Icons.CHECK_CIRCLE
        if c in ("malas", "borrosas"): return ft.Icons.CANCEL
        if c == "sin_estrellas":       return ft.Icons.REMOVE_CIRCLE
        return ft.Icons.LABEL_OUTLINE

    # ── Cerrar dialog ─────────────────────────────────────────
    def _on_cerrar(self, e):
        ui_helpers.pop_dialog(self.page, self._dialog)

        if self.current_file and self.folder_path and self.on_image_selected:
            self.on_image_selected(
                os.path.join(self.folder_path, self.current_file)
            )

        self._limpiar_temp()

    # ── Limpieza de temporales ────────────────────────────────
    def _limpiar_temp(self):
        for attr in ("temp_image_path", "temp_grayscale_path"):
            path = getattr(self, attr, None)
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except Exception:
                    pass
        self.temp_image_path     = None
        self.temp_grayscale_path = None

    def cleanup(self):
        self._limpiar_temp()
        # Flet 1.x: quita el diálogo de la pila si quedó abierto
        ui_helpers.pop_dialog(self.page, self._dialog)

    # ── Cambiar categoría ─────────────────────────────────────
    def change_category(self, new_cat: str):
        if not self.current_file or not new_cat:
            return
        old_cat               = self.current_category
        self.current_category = new_cat

        if self.category_text:
            self.category_text.value = new_cat
            self.category_text.color = self._cat_color(new_cat)
            self.page.update()

        ui_helpers.show_snack(
            self.page, f"Categoría: {old_cat} → {new_cat}",
            bgcolor=ft.Colors.GREY_900,
        )

        if self.on_category_changed:
            self.on_category_changed(self.current_file, new_cat)

    # ── Actualizar contraste ──────────────────────────────────
    def update_image_with_contrast(self, new_contrast: float):
        if not self.current_file or not self.folder_path:
            return

        self.contrast_level = new_contrast
        if self.contrast_info_text:
            self.contrast_info_text.value = f"Contraste: {new_contrast:.1f}x"

        # Muestra loading en los contenedores
        loading = ft.Column(
            [ft.ProgressRing(width=36, height=36),
             ft.Text("Procesando...", size=13)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
        )
        if self.image_container:
            self.image_container.content = loading
        if self.gray_container:
            self.gray_container.content = loading
        self.page.update()

        file_path = os.path.join(self.folder_path, self.current_file)

        results = {}
        def _c(): results['c'] = self.fits_processor.process_fits_image(
            file_path, new_contrast)
        def _g(): results['g'] = self.fits_processor.process_fits_image_grayscale(
            file_path, new_contrast)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            concurrent.futures.wait([ex.submit(_c), ex.submit(_g)])

        self._limpiar_temp()
        ip, err, _  = results.get('c', (None, "Error", None))
        gp, errg, _ = results.get('g', (None, "Error", None))
        self.temp_image_path     = ip
        self.temp_grayscale_path = gp

        if self.image_container:
            self.image_container.content = (
                ft.Image(src=ip, width=600, height=600,
                         fit=ft.BoxFit.CONTAIN)
                if ip else ft.Text(f"Error: {err}",
                                   color=ft.Colors.RED_500)
            )
        if self.gray_container:
            self.gray_container.content = (
                ft.Image(src=gp, width=600, height=600,
                         fit=ft.BoxFit.CONTAIN)
                if gp else ft.Text(f"Error: {errg}",
                                   color=ft.Colors.RED_500)
            )
        self.page.update()

    # ── Contenedor de imagen ──────────────────────────────────
    def _img_box(self, path: str, err_msg: str) -> ft.Container:
        if path:
            return ft.Container(
                content=ft.Image(src=path, width=600, height=600,
                                 fit=ft.BoxFit.CONTAIN),
                width=600, height=600,
                border=ft.Border.all(2, ft.Colors.BLUE_300),
                border_radius=12,
                alignment=ft.Alignment(0, 0),
            )
        return ft.Container(
            content=ft.Column([
                ft.Icon(ft.Icons.ERROR_OUTLINE,
                        color=ft.Colors.RED_500, size=40),
                ft.Text(f"Error: {err_msg}",
                        color=ft.Colors.RED_500,
                        text_align=ft.TextAlign.CENTER),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               alignment=ft.MainAxisAlignment.CENTER),
            width=600, height=600,
            border=ft.Border.all(2, ft.Colors.RED_200),
            border_radius=12,
            alignment=ft.Alignment(0, 0),
            bgcolor=ft.Colors.RED_50,
        )

    # ── Mostrar detalles ──────────────────────────────────────
    def show_file_details(self, file: str, category: str = None,
                          contrast_level: float = 1.0):
        self.current_file     = file
        self.current_category = category or "Sin clasificar"
        self.contrast_level   = contrast_level
        file_path = os.path.join(self.folder_path, file)

        # Dialog nuevo + spinner mientras procesa
        self._dialog = self._build_dialog()
        self._dialog.title = ft.Text("Procesando imagen...",
                                     size=18, color=ft.Colors.BLUE_700)
        self._dialog_content.controls = [
            ft.Container(
                content=ft.Column([
                    ft.ProgressRing(width=60, height=60),
                    ft.Text("Cargando archivo FITS...", size=15),
                    ft.Text("(Imagen grande — unos segundos)",
                            size=12, color=ft.Colors.GREY_500),
                ], alignment=ft.MainAxisAlignment.CENTER,
                   horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                   spacing=14),
                alignment=ft.Alignment(0, 0),
                height=200,
            )
        ]
        ui_helpers.open_dialog(self.page, self._dialog)

        # ── Procesar en paralelo ──────────────────────────────
        results = {}
        def _c(): results['c'] = self.fits_processor.process_fits_image(
            file_path, contrast_level)
        def _g(): results['g'] = self.fits_processor.process_fits_image_grayscale(
            file_path, contrast_level)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            concurrent.futures.wait([ex.submit(_c), ex.submit(_g)])

        self._limpiar_temp()
        img_path,  err,  header = results.get('c', (None, "Error", None))
        gray_path, errg, _      = results.get('g', (None, "Error", None))
        self.temp_image_path     = img_path
        self.temp_grayscale_path = gray_path

        # ── Construye contenido del dialog ────────────────────

        # Info archivo
        info_section = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.FILE_PRESENT,
                            color=ft.Colors.BLUE_500, size=20),
                    ft.Text(file, size=16, weight=ft.FontWeight.BOLD,
                            color=ft.Colors.BLUE_700),
                ], spacing=8),
                ft.Text(file_path, size=12, color=ft.Colors.GREY_700,
                        overflow=ft.TextOverflow.ELLIPSIS, max_lines=1),
            ]),
            padding=ft.Padding.all(12),
            border_radius=8,
            bgcolor=ft.Colors.BLUE_50,
        )

        # Categoría
        self.category_text = ft.Text(
            self.current_category, size=15,
            weight=ft.FontWeight.BOLD,
            color=self._cat_color(self.current_category),
        )
        cat_section = ft.Container(
            content=ft.Row([
                ft.Icon(self._cat_icon(self.current_category),
                        color=self._cat_color(self.current_category)),
                ft.Text("Categoría:", size=14),
                self.category_text,
            ], spacing=8),
            padding=ft.Padding.all(10),
            border_radius=8,
            bgcolor=self._cat_bg(self.current_category),
        )

        # Botones categoría
        def _btn(label, icon, color, cat):
            return ft.FilledButton(
                label, icon=icon,
                style=ft.ButtonStyle(
                    bgcolor=color, color=ft.Colors.WHITE,
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
                on_click=lambda e: self.change_category(cat),
            )

        cat_buttons = ft.Container(
            content=ft.Row([
                ft.Text("Cambiar:", size=14, weight=ft.FontWeight.BOLD),
                _btn("Buenas",        ft.Icons.CHECK_CIRCLE_OUTLINE,
                     ft.Colors.GREEN_700, "buenas"),
                _btn("Malas",         ft.Icons.CANCEL_OUTLINED,
                     ft.Colors.RED_700, "borrosas"),
                _btn("Sin estrellas", ft.Icons.REMOVE_CIRCLE_OUTLINE,
                     ft.Colors.AMBER_700, "sin_estrellas"),
            ], spacing=10),
            padding=ft.Padding.all(12),
            border_radius=8,
            bgcolor=ft.Colors.GREY_100,
        )

        # Contraste
        self.contrast_info_text = ft.Text(
            f"Contraste: {self.contrast_level:.1f}x",
            size=14, weight=ft.FontWeight.BOLD,
            color=ft.Colors.BLUE_700,
        )
        contrast_section = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.CONTRAST, color=ft.Colors.BLUE_700),
                ft.Text("Contraste:", size=14),
                ft.IconButton(ft.Icons.EXPOSURE_NEG_1,
                    icon_color=ft.Colors.BLUE_700, tooltip="Reducir",
                    on_click=lambda e: self.update_image_with_contrast(
                        self.contrast_level * 1.5)),
                ft.IconButton(ft.Icons.EXPOSURE_PLUS_1,
                    icon_color=ft.Colors.BLUE_700, tooltip="Aumentar",
                    on_click=lambda e: self.update_image_with_contrast(
                        self.contrast_level * 0.7)),
                ft.IconButton(ft.Icons.RESTART_ALT,
                    icon_color=ft.Colors.ORANGE_700, tooltip="Restablecer",
                    on_click=lambda e: self.update_image_with_contrast(1.0)),
                self.contrast_info_text,
            ], spacing=8),
            padding=ft.Padding.all(10),
            border_radius=8,
            bgcolor=ft.Colors.GREY_100,
        )

        # Tabs manuales
        self.image_container = self._img_box(img_path, err)
        self.gray_container  = self._img_box(gray_path, errg)

        vista_actual = [0]
        self.vista_color  = ft.Container(content=self.image_container,
                                         visible=True)
        self.vista_grises = ft.Container(content=self.gray_container,
                                         visible=False)

        img_stack = ft.Stack(
            controls=[self.vista_color, self.vista_grises],
            width=620, height=620,
        )

        lbl_c = ft.Text("🎨 Color",  size=13, color=ft.Colors.WHITE,
                         weight=ft.FontWeight.BOLD)
        lbl_g = ft.Text("⬛ Grises", size=13, color=ft.Colors.BLUE_300)

        btn_c = ft.Container(content=lbl_c, bgcolor=ft.Colors.BLUE_700,
            border_radius=ft.BorderRadius(top_left=8, top_right=0,
                                          bottom_left=8, bottom_right=0),
            padding=ft.Padding.all(10), width=110)
        btn_g = ft.Container(content=lbl_g, bgcolor=ft.Colors.BLUE_100,
            border_radius=ft.BorderRadius(top_left=0, top_right=8,
                                          bottom_left=0, bottom_right=8),
            padding=ft.Padding.all(10), width=110)

        def _switch(idx):
            vista_actual[0]   = idx
            self.vista_color.visible  = (idx == 0)
            self.vista_grises.visible = (idx == 1)
            btn_c.bgcolor = ft.Colors.BLUE_700 if idx == 0 else ft.Colors.BLUE_100
            btn_g.bgcolor = ft.Colors.BLUE_700 if idx == 1 else ft.Colors.BLUE_100
            lbl_c.color   = ft.Colors.WHITE    if idx == 0 else ft.Colors.BLUE_300
            lbl_g.color   = ft.Colors.WHITE    if idx == 1 else ft.Colors.BLUE_300
            lbl_c.weight  = ft.FontWeight.BOLD   if idx == 0 else ft.FontWeight.NORMAL
            lbl_g.weight  = ft.FontWeight.BOLD   if idx == 1 else ft.FontWeight.NORMAL
            self.page.update()

        btn_c.on_click = lambda e: _switch(0)
        btn_g.on_click = lambda e: _switch(1)

        tabs = ft.Column(spacing=0, width=620, controls=[
            ft.Row([btn_c, btn_g], spacing=0),
            img_stack,
        ])

        # Encabezado FITS
        header_panel = ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.INFO_OUTLINE,
                                color=ft.Colors.BLUE_700, size=16),
                        ft.Text("Encabezado FITS", size=14,
                                weight=ft.FontWeight.BOLD),
                    ], spacing=6),
                    padding=ft.Padding.all(10),
                    bgcolor=ft.Colors.BLUE_100,
                    border_radius=ft.BorderRadius(
                        top_left=8, top_right=8,
                        bottom_left=0, bottom_right=0),
                ),
                ft.Container(
                    content=ft.Column([
                        ft.Text(
                            self.fits_processor.format_header_info(header)
                            if header else "Sin información",
                            selectable=True, size=12,
                            font_family="monospace",
                        )
                    ], scroll=ft.ScrollMode.AUTO),
                    width=300, height=570,
                    padding=ft.Padding.all(10),
                    bgcolor=ft.Colors.GREY_50,
                ),
            ], spacing=0),
            width=300, height=620,
            border=ft.Border.all(2, ft.Colors.BLUE_200),
            border_radius=8,
        )

        # ── Actualiza dialog existente ─────────────────────────
        self._dialog.title = ft.Row([
            ft.Icon(ft.Icons.VISIBILITY, color=ft.Colors.BLUE_700, size=24),
            ft.Text(f"Visualización — {file}", size=19,
                    weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_700),
        ], spacing=8)

        self._dialog_content.controls = [
            info_section,
            cat_section,
            cat_buttons,
            ft.Divider(color=ft.Colors.BLUE_200),
            contrast_section,
            ft.Row([tabs, header_panel], spacing=20,
                   vertical_alignment=ft.CrossAxisAlignment.START),
        ]

        # Dialog ya está open=True — solo actualiza contenido
        self.page.update()