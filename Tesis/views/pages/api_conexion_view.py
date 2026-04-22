import flet as ft
import time
from views.layouts.main_layout import MainLayout
from controllers.api_conexion_controller import ApiConexionController
from core.i18n import I18n, T, BT
from configs.theme import get_colors, Sizes


class ApiConexionView:
    def __init__(self, page, router):
        self.page = page
        self.router = router
        self.controller = ApiConexionController()
        self._fits_path = None
        self._log_ref = None
        self._current_step = 0  # 0: configuración, 1: procesando, 2: completado

    # ── Log helper ────────────────────────────────────────────
    def _add_log(self, msg: str, color=None):
        if self._log_ref is None:
            return
        colors = get_colors(self.page)
        ts = time.strftime("%H:%M:%S")
        
        # Determinar icono según tipo de mensaje
        icon = ft.Icons.INFO_OUTLINE
        if "✅" in msg or "éxito" in msg.lower() or "completado" in msg.lower():
            icon = ft.Icons.CHECK_CIRCLE_OUTLINE
            color = color or ft.Colors.GREEN_400
        elif "❌" in msg or "error" in msg.lower() or "falló" in msg.lower():
            icon = ft.Icons.ERROR_OUTLINE
            color = color or ft.Colors.RED_400
        elif "⚠️" in msg or "advertencia" in msg.lower():
            icon = ft.Icons.WARNING_AMBER
            color = color or ft.Colors.AMBER_400
        elif "🚀" in msg or "iniciando" in msg.lower():
            icon = ft.Icons.PLAY_ARROW
            color = color or ft.Colors.BLUE_400
        
        self._log_ref.controls.append(
            ft.Container(
                content=ft.Row([
                    ft.Icon(icon, size=14, color=color or ft.Colors.GREY_500),
                    ft.Text(f"[{ts}]", size=11, color=ft.Colors.GREY_600),
                    ft.Text(msg, size=12, color=color or colors["text"], expand=True),
                ], spacing=8),
                padding=ft.Padding(left=8, top=4, right=8, bottom=4),
            )
        )
        try:
            self._log_ref.update()
        except Exception:
            pass

    def _clear_log(self):
        if self._log_ref:
            self._log_ref.controls.clear()
            self._log_ref.update()

    # ── Step indicators ───────────────────────────────────────
    def _update_step_indicator(self, step: int):
        """Actualiza los indicadores de paso (1, 2, 3)"""
        colors = get_colors(self.page)
        
        steps = [
            {"name": "1. Configurar", "icon": ft.Icons.SETTINGS},
            {"name": "2. Procesar", "icon": ft.Icons.CLOUD_UPLOAD},
            {"name": "3. Resultados", "icon": ft.Icons.DATA_USAGE},
        ]
        
        step_indicators = []
        for i, step_info in enumerate(steps):
            is_active = i == step
            is_completed = i < step
            
            if is_completed:
                color = ft.Colors.GREEN_400
                icon = ft.Icons.CHECK_CIRCLE
                bg_color = ft.Colors.GREEN_50
            elif is_active:
                color = colors["button_bg"]
                icon = step_info["icon"]
                bg_color = ft.Colors.with_opacity(0.1, colors["button_bg"])
            else:
                color = ft.Colors.GREY_400
                icon = step_info["icon"]
                bg_color = ft.Colors.GREY_50
            
            step_indicators.append(
                ft.Container(
                    content=ft.Column([
                        ft.Icon(icon, color=color, size=24),
                        ft.Text(step_info["name"], size=12, color=color, weight=ft.FontWeight.BOLD if is_active else ft.FontWeight.NORMAL),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=5),
                    padding=ft.Padding.all(10),
                    bgcolor=bg_color,
                    border_radius=10,
                    expand=True,
                )
            )
        
        # Conectar con líneas
        row = ft.Row(step_indicators, spacing=10, expand=True)
        
        if hasattr(self, '_step_container'):
            self._step_container.content = row
            self._step_container.update()
        else:
            self._step_container = ft.Container(content=row, margin=ft.Margin(0, 0, 0, 20))
        
        return self._step_container

    # ── Tarjeta de estado ─────────────────────────────────────
    def _build_status_card(self, colors):
        """Construye la tarjeta de estado principal"""
        
        # Icono de estado
        self.status_icon = ft.Icon(ft.Icons.PENDING, size=48, color=ft.Colors.ORANGE_400)
        
        # Título de estado
        self.status_title = ft.Text(
            "Listo para comenzar",
            size=20,
            weight=ft.FontWeight.BOLD,
            color=colors["text_primary"],
            text_align=ft.TextAlign.CENTER,
        )
        
        # Subtítulo de estado
        self.status_subtitle = ft.Text(
            "Sigue los pasos para procesar tu imagen astronómica",
            size=14,
            color=colors["text_secondary"],
            text_align=ft.TextAlign.CENTER,
        )
        
        # Información del archivo
        self.file_info = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.IMAGE, size=16, color=colors["button_bg"]),
                ft.Text("Archivo: No seleccionado", size=13, color=colors["text_secondary"]),
            ], spacing=5),
            visible=False,
        )
        
        return ft.Container(
            content=ft.Column([
                self.status_icon,
                ft.Container(height=10),
                self.status_title,
                self.status_subtitle,
                ft.Container(height=10),
                self.file_info,
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=5),
            padding=ft.Padding.all(20),
            bgcolor=ft.Colors.with_opacity(0.05, colors["panel_bg"]),
            border_radius=15,
            margin=ft.Margin(0, 0, 0, 20),
        )

    # ── Tarjeta de API Key ────────────────────────────────────
    def _build_api_key_card(self, colors, ctrl):
        """Construye la tarjeta de configuración de API Key"""
        
        key_actual = ctrl.get_api_key()
        key_masked = ctrl.get_api_key_masked()
        
        self.key_status = ft.Text(
            f"✅ Clave configurada: {key_masked}" if key_actual else "⚠️ No hay clave configurada",
            size=12,
            color=ft.Colors.GREEN_600 if key_actual else ft.Colors.ORANGE_600,
        )
        
        self.key_field = ft.TextField(
            label="Clave API de Astrometry.net",
            hint_text="Ingresa tu API key",
            password=True,
            can_reveal_password=True,
            prefix_icon=ft.Icons.KEY,
            border_color=colors["panel_border"],
            focused_border_color=colors["button_bg"],
            expand=True,
        )
        
        def _guardar_key(e):
            if not self.key_field.value:
                self._add_log("⚠️ Por favor ingresa una API key", ft.Colors.AMBER_400)
                return
            
            ok, msg = ctrl.save_api_key(self.key_field.value)
            if ok:
                self.key_status.value = f"✅ Clave configurada: {ctrl.get_api_key_masked()}"
                self.key_status.color = ft.Colors.GREEN_600
                self._add_log("✅ API key guardada correctamente", ft.Colors.GREEN_400)
                self.key_field.value = ""
                self.key_field.update()
            else:
                self.key_status.value = "❌ Clave inválida"
                self.key_status.color = ft.Colors.RED_400
                self._add_log("❌ La API key es inválida", ft.Colors.RED_400)
            self.key_status.update()
        
        btn_guardar = ft.FilledButton(
            "Guardar",
            icon=ft.Icons.SAVE,
            on_click=_guardar_key,
            style=ft.ButtonStyle(bgcolor=colors["button_bg"]),
        )
        
        return ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.LOCK, color=colors["button_bg"]),
                        ft.Text("Configuración de API", size=16, weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
                    ], spacing=8),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    self.key_status,
                    ft.Row([self.key_field, btn_guardar], spacing=10),
                    ft.Text(
                        "💡 No tienes clave? Obtén una gratis en http://astrometry.net",
                        size=11,
                        color=ft.Colors.BLUE_600,
                        italic=True,
                    ),
                ], spacing=12),
                padding=ft.Padding.all(15),
            ),
            elevation=2,
        )

    # ── Tarjeta de acción principal ───────────────────────────
    def _build_action_card(self, colors):
        """Construye la tarjeta con los botones de acción"""
        
        # Botón principal (cambia según el paso)
        self.main_button = ft.FilledButton(
            "▶️ Iniciar Procesamiento",
            icon=ft.Icons.PLAY_ARROW,
            on_click=self._start_processing,
            style=ft.ButtonStyle(
                bgcolor=colors["button_bg"],
                color=ft.Colors.WHITE,
                padding=20,
            ),
            expand=True,
        )
        
        # Botón secundario
        self.secondary_button = ft.OutlinedButton(
            "🔄 Verificar Archivos",
            icon=ft.Icons.REFRESH,
            on_click=self._verify_files,
        )
        
        # Botón continuar (se muestra solo al final)
        self.continue_button = ft.FilledButton(
            "➡️ Continuar al Análisis",
            icon=ft.Icons.ARROW_FORWARD,
            on_click=lambda e: self.router.navigate("/api_resultados"),
            visible=False,
            style=ft.ButtonStyle(bgcolor=ft.Colors.GREEN_600),
        )
        
        # Barra de progreso
        self.progress_bar = ft.ProgressBar(
            visible=False,
            color=colors["button_bg"],
            bgcolor=ft.Colors.with_opacity(0.2, colors["button_bg"]),
        )
        
        self.progress_text = ft.Text("", size=12, color=colors["text_secondary"], visible=False)
        
        return ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Text("🎯 Acciones", size=16, weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    ft.Row([self.main_button, self.secondary_button], spacing=10),
                    ft.Column([self.progress_bar, self.progress_text], spacing=5),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    self.continue_button,
                ], spacing=15),
                padding=ft.Padding.all(15),
            ),
            elevation=2,
        )

    # ── Panel de resultados ───────────────────────────────────
    def _build_results_preview(self, colors):
        """Construye un panel de vista previa de resultados"""
        
        self.results_card = ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.BAR_CHART, color=ft.Colors.GREEN_600),
                        ft.Text("Resultados de la Calibración", size=16, weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
                    ], spacing=8),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    ft.Column([
                        self._build_result_row("🌐 Centro (RA)", "--", colors),
                        self._build_result_row("📍 Centro (Dec)", "--", colors),
                        self._build_result_row("📏 Escala", "--", colors),
                        self._build_result_row("🎯 Orientación", "--", colors),
                        self._build_result_row("📐 Radio", "--", colors),
                    ], spacing=8),
                ], spacing=12),
                padding=ft.Padding.all(15),
            ),
            elevation=2,
            visible=False,
        )
        
        return self.results_card
    
    def _build_result_row(self, label: str, value: str, colors):
        return ft.Container(
            content=ft.Row([
                ft.Text(label, size=13, weight=ft.FontWeight.BOLD, color=colors["text_secondary"], width=120),
                ft.Text(value, size=13, color=colors["text_primary"], expand=True),
            ]),
            padding=ft.Padding(left=0, top=5, right=0, bottom=5),
        )
    
    def _update_results_display(self, calibration_data: dict):
        """Actualiza el panel con los datos de calibración"""
        if not calibration_data:
            return
        
        # Buscar el contenedor de resultados
        if hasattr(self, 'results_card') and self.results_card.visible:
            # Actualizar valores (esto es simplificado, necesitarías guardar referencias)
            self._add_log(f"📊 Datos obtenidos: RA={calibration_data.get('Centro (RA)', 'N/A')}", ft.Colors.GREEN_400)

    # ── Lógica de procesamiento ───────────────────────────────
    def _update_ui_state(self, step: int, message: str = "", error: bool = False):
        """Actualiza la interfaz según el estado del procesamiento"""
        colors = get_colors(self.page)
        
        self._current_step = step
        
        if step == 0:  # Configuración
            self.status_icon.name = ft.Icons.SETTINGS
            self.status_icon.color = colors["button_bg"]
            self.status_title.value = "Listo para comenzar"
            self.status_subtitle.value = "Verifica tu API key y los archivos"
            self.main_button.text = "▶️ Iniciar Procesamiento"
            self.main_button.icon = ft.Icons.PLAY_ARROW
            self.continue_button.visible = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            
        elif step == 1:  # Procesando
            self.status_icon.name = ft.Icons.HOURGLASS_EMPTY
            self.status_icon.color = ft.Colors.ORANGE_400
            self.status_title.value = "Procesando imagen..."
            self.status_subtitle.value = message or "Subiendo y resolviendo imagen"
            self.main_button.text = "⏳ Procesando..."
            self.main_button.disabled = True
            self.secondary_button.disabled = True
            self.progress_bar.visible = True
            self.progress_text.visible = True
            self.progress_text.value = message or "Iniciando..."
            
        elif step == 2:  # Completado
            self.status_icon.name = ft.Icons.CHECK_CIRCLE
            self.status_icon.color = ft.Colors.GREEN_400
            self.status_title.value = "¡Procesamiento Completado!"
            self.status_subtitle.value = message or "La imagen fue resuelta exitosamente"
            self.main_button.text = "✅ Completado"
            self.main_button.disabled = True
            self.secondary_button.disabled = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            self.continue_button.visible = True
            
        elif step == -1:  # Error
            self.status_icon.name = ft.Icons.ERROR
            self.status_icon.color = ft.Colors.RED_400
            self.status_title.value = "Error en el Procesamiento"
            self.status_subtitle.value = message or "Ocurrió un error"
            self.main_button.text = "🔄 Reintentar"
            self.main_button.disabled = False
            self.secondary_button.disabled = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            self.continue_button.visible = False
        
        # Actualizar indicador de pasos
        step_idx = 0 if step == 0 else (1 if step == 1 else (2 if step == 2 else 0))
        self._update_step_indicator(step_idx)
        
        # Actualizar UI
        self.status_icon.update()
        self.status_title.update()
        self.status_subtitle.update()
        self.main_button.update()
        self.secondary_button.update()
        self.continue_button.update()
        self.progress_bar.update()
        self.progress_text.update()
        self.page.update()
    
    def _verify_files(self, e=None):
        """Verifica archivos sin iniciar procesamiento"""
        ctrl = self.controller
        
        if not ctrl.get_api_key():
            self._add_log("⚠️ Primero configura tu API key", ft.Colors.AMBER_400)
            return
        
        self._add_log("🔍 Verificando archivos...")
        
        carpeta = ctrl.get_carpeta()
        if not carpeta:
            self._add_log("❌ No hay directorio seleccionado", ft.Colors.RED_400)
            return
        
        ctrl.setup_output_dir()
        df = ctrl.cargar_csv()
        
        if df is None:
            self._add_log("❌ No se encontró el archivo CSV", ft.Colors.RED_400)
            return
        
        self._fits_path = ctrl.find_first_good_fits(df)
        
        if self._fits_path:
            import os
            self._add_log(f"✅ Archivo listo: {os.path.basename(self._fits_path)}", ft.Colors.GREEN_400)
            self.file_info.visible = True
            self.file_info.content.controls[1].value = f"Archivo: {os.path.basename(self._fits_path)}"
            self.file_info.update()
        else:
            self._add_log("❌ No se encontraron archivos FITS válidos", ft.Colors.RED_400)
    
    def _start_processing(self, e=None):
        """Inicia el procesamiento de la imagen"""
        ctrl = self.controller
        
        # Verificar API key
        if not ctrl.get_api_key():
            self._add_log("⚠️ Configura tu API key primero", ft.Colors.AMBER_400)
            return
        
        # Verificar archivo FITS
        if not self._fits_path:
            self._add_log("🔍 Verificando archivos primero...", ft.Colors.BLUE_400)
            self._verify_files()
            if not self._fits_path:
                return
        
        # Actualizar UI a estado de procesamiento
        self._clear_log()
        self._update_ui_state(1, "Subiendo imagen a Astrometry.net...")
        
        def _on_log(msg):
            self._add_log(msg)
            # Actualizar progreso según el mensaje
            if "subiendo" in msg.lower():
                self.progress_text.value = "📤 Subiendo imagen..."
            elif "job id" in msg.lower():
                self.progress_text.value = "⏳ Esperando en cola..."
            elif "verificando estado" in msg.lower():
                self.progress_text.value = "🔍 Resolviendo coordenadas..."
            elif "calibración" in msg.lower():
                self.progress_text.value = "📊 Obteniendo datos..."
            elif "descargando" in msg.lower():
                self.progress_text.value = "💾 Descargando resultados..."
            self.progress_text.update()
        
        def _on_done(ok, err):
            if ok:
                self._update_ui_state(2, "¡La imagen fue resuelta exitosamente!")
                self._add_log("🎉 Procesamiento completado con éxito", ft.Colors.GREEN_400)
                self._add_log("📁 Los resultados están listos para el análisis", ft.Colors.GREEN_400)
            else:
                self._update_ui_state(-1, err or "Error en el procesamiento")
                self._add_log(f"❌ Error: {err}", ft.Colors.RED_400)
        
        # Iniciar procesamiento
        ctrl.iniciar_procesamiento(
            self._fits_path,
            ctrl.output_dir or ctrl.setup_output_dir(),
            _on_log, _on_done,
        )

    # ── Layout principal ──────────────────────────────────────
    def render(self):
        colors = get_colors(self.page)
        ctrl = self.controller
        
        # Crear componentes
        step_indicator = self._update_step_indicator(0)
        status_card = self._build_status_card(colors)
        api_key_card = self._build_api_key_card(colors, ctrl)
        action_card = self._build_action_card(colors)
        
        # Panel de log
        log_lv = ft.ListView(
            spacing=2,
            height=250,
            padding=ft.Padding.all(8),
            auto_scroll=True,
        )
        self._log_ref = log_lv
        
        log_card = ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.TERMINAL, color=colors["button_bg"]),
                        ft.Text("Registro de Actividad", size=14, weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
                    ], spacing=8),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    log_lv,
                ], spacing=10),
                padding=ft.Padding.all(12),
            ),
            elevation=1,
        )
        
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
                        spacing=20,
                        controls=[
                            T("api_conexion.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_MEDIUM,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),
                            
                            step_indicator,
                            status_card,
                            api_key_card,
                            action_card,
                            log_card,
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