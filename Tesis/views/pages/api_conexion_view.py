import flet as ft
import time
import threading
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
        self._current_step = 0
        self._processing = False
        self._log_queue = []  # Cola de mensajes para UI

    # ── Log helper con actualización forzada ───────────────────
    def _add_log(self, msg: str, color=None):
        """Añade un mensaje al log desde cualquier hilo."""
        if self._log_ref is None:
            return

        colors = get_colors(self.page)
        ts = time.strftime("%H:%M:%S")

        # Determinar icono y color
        icon = ft.Icons.INFO_OUTLINE
        if "✅" in msg or "éxito" in msg.lower() or "completado" in msg.lower():
            icon  = ft.Icons.CHECK_CIRCLE_OUTLINE
            color = color or ft.Colors.GREEN_400
        elif "❌" in msg or "error" in msg.lower() or "falló" in msg.lower():
            icon  = ft.Icons.ERROR_OUTLINE
            color = color or ft.Colors.RED_400
        elif "⚠️" in msg or "advertencia" in msg.lower():
            icon  = ft.Icons.WARNING_AMBER
            color = color or ft.Colors.AMBER_400
        elif "🚀" in msg or "iniciando" in msg.lower():
            icon  = ft.Icons.PLAY_ARROW
            color = color or ft.Colors.BLUE_400
        elif "descargando" in msg.lower():
            icon  = ft.Icons.DOWNLOAD
            color = color or ft.Colors.CYAN_400
        elif "calibración" in msg.lower():
            icon  = ft.Icons.ANALYTICS
            color = color or ft.Colors.PURPLE_400

        log_entry = ft.Container(
            content=ft.Row([
                ft.Icon(icon, size=14,
                        color=color or ft.Colors.GREY_500),
                ft.Text(f"[{ts}]", size=11,
                        color=ft.Colors.GREY_600),
                ft.Text(msg, size=12,
                        color=color or colors["text"],
                        expand=True),
            ], spacing=8),
            padding=ft.Padding(left=8, top=4,
                            right=8, bottom=4),
        )

        # Agrega a cola
        self._log_queue.append(log_entry)

        if threading.current_thread() is threading.main_thread():
            # Estamos en el hilo principal → actualiza directo
            self._flush_log_queue()
        else:
            # Hilo secundario → usa page.run_thread para
            # ejecutar en el executor de Flet (Flet 0.81)
            self.page.run_thread(self._flush_log_queue)
    
    def _flush_log_queue(self):
        """Procesa la cola de mensajes — siempre en hilo de Flet."""
        if not self._log_ref or not self._log_queue:
            return
        for entry in self._log_queue:
            self._log_ref.controls.append(entry)
        self._log_queue.clear()
        try:
            self._log_ref.update()
            self.page.update()
        except Exception as e:
            print(f"Error actualizando log: {e}")
    
    async def _flush_log_queue_async(self):
        """Versión asíncrona para actualizar desde hilos secundarios"""
        if self._log_ref and self._log_queue:
            for entry in self._log_queue:
                self._log_ref.controls.append(entry)
            self._log_queue.clear()
            try:
                await self._log_ref.update_async()
                await self.page.update_async()
            except Exception as e:
                print(f"Error actualizando log async: {e}")

    def _clear_log(self):
        if self._log_ref:
            self._log_ref.controls.clear()
            try:
                self._log_ref.update()
                self.page.update()
            except Exception:
                pass

    # ── Step indicators ───────────────────────────────────────
    def _update_step_indicator(self, step: int):
        """Actualiza los indicadores de paso (1, 2, 3)"""
        colors = get_colors(self.page)
        
        steps = [
            {"name": I18n.t("api_conexion.paso_configurar"), "icon": ft.Icons.SETTINGS},
            {"name": I18n.t("api_conexion.paso_procesar"), "icon": ft.Icons.CLOUD_UPLOAD},
            {"name": I18n.t("api_conexion.paso_resultados"), "icon": ft.Icons.DATA_USAGE},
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
        
        self.status_icon = ft.Icon(ft.Icons.PENDING, size=48, color=ft.Colors.ORANGE_400)
        self.status_title = ft.Text(
            I18n.t("api_conexion.listo"),
            size=20,
            weight=ft.FontWeight.BOLD,
            color=colors["text_primary"],
            text_align=ft.TextAlign.CENTER,
        )
        self.status_subtitle = ft.Text(
            I18n.t("api_conexion.subtitulo_listo"),
            size=14,
            color=colors["text_secondary"],
            text_align=ft.TextAlign.CENTER,
        )
        
        self.file_info = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.IMAGE, size=16, color=colors["button_bg"]),
                ft.Text(
                    I18n.t("api_conexion.archivo_no_sel"),
                    size=13,
                    color=colors["text_secondary"],
                ),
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
            I18n.t("api_conexion.api_configurada").format(key=key_masked)
            if key_actual
            else I18n.t("api_conexion.api_sin_configurar"),
            size=12,
            color=ft.Colors.GREEN_600 if key_actual else ft.Colors.ORANGE_600,
        )
        
        self.key_field = ft.TextField(
            label=I18n.t("api_conexion.api_key_label"),
            hint_text=I18n.t("api_conexion.api_ingresar"),
            password=True,
            can_reveal_password=True,
            prefix_icon=ft.Icons.KEY,
            border_color=colors["panel_border"],
            focused_border_color=colors["button_bg"],
            expand=True,
        )
        
        def _guardar_key(e):
            if not self.key_field.value:
                self._add_log(
                    I18n.t("api_conexion.api_sin_ingresar"),
                    ft.Colors.AMBER_400,
                )
                return
            
            ok, msg = ctrl.save_api_key(self.key_field.value)
            if ok:
                self.key_status.value = I18n.t(
                    "api_conexion.api_configurada"
                ).format(key=ctrl.get_api_key_masked())
                self.key_status.color = ft.Colors.GREEN_600
                self._add_log(
                    I18n.t("api_conexion.api_guardada"),
                    ft.Colors.GREEN_400,
                )
                self.key_field.value = ""
            else:
                self.key_status.value = I18n.t("api_conexion.api_invalida")
                self.key_status.color = ft.Colors.RED_400
                self._add_log(
                    I18n.t("api_conexion.api_invalida"),
                    ft.Colors.RED_400,
                )
            self.key_status.update()
            self.key_field.update()
            self.page.update()
        
        btn_guardar = ft.FilledButton(
            I18n.t("api_conexion.guardar"),
            icon=ft.Icons.SAVE,
            on_click=_guardar_key,
            style=ft.ButtonStyle(bgcolor=colors["button_bg"]),
        )
        
        return ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.LOCK, color=colors["button_bg"]),
                        ft.Text(
                            I18n.t("api_conexion.config_api"),
                            size=16,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"],
                        ),
                    ], spacing=8),
                    ft.Divider(height=1, color=colors["panel_border"]),
                    self.key_status,
                    ft.Row([self.key_field, btn_guardar], spacing=10),
                    ft.Text(
                        I18n.t("api_conexion.api_ayuda"),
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
        
        self.main_button = ft.FilledButton(
            I18n.t("api_conexion.iniciar"),
            icon=ft.Icons.PLAY_ARROW,
            on_click=self._start_processing,
            style=ft.ButtonStyle(
                bgcolor=colors["button_bg"],
                color=ft.Colors.WHITE,
                padding=20,
            ),
            expand=True,
        )
        
        self.secondary_button = ft.OutlinedButton(
            I18n.t("api_conexion.verificar"),
            icon=ft.Icons.REFRESH,
            on_click=self._verify_files,
        )
        
        self.continue_button = ft.FilledButton(
            I18n.t("api_conexion.continuar_analisis"),
            icon=ft.Icons.ARROW_FORWARD,
            on_click=lambda e: self.router.navigate("/api_resultados"),
            visible=False,
            style=ft.ButtonStyle(bgcolor=ft.Colors.GREEN_600),
        )
        
        self.progress_bar = ft.ProgressBar(
            visible=False,
            color=colors["button_bg"],
            bgcolor=ft.Colors.with_opacity(0.2, colors["button_bg"]),
        )
        
        self.progress_text = ft.Text("", size=12, color=colors["text_secondary"], visible=False)
        
        return ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Text(
                        I18n.t("api_conexion.acciones"),
                        size=16,
                        weight=ft.FontWeight.BOLD,
                        color=colors["text_primary"],
                    ),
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

    # ── Lógica de procesamiento ───────────────────────────────
    def _update_ui_state(self, step: int, message: str = "", error: bool = False):
        """Actualiza la interfaz según el estado del procesamiento"""
        colors = get_colors(self.page)
        
        self._current_step = step
        
        if step == 0:  # Configuración
            self.status_icon.name = ft.Icons.SETTINGS
            self.status_icon.color = colors["button_bg"]
            self.status_title.value = I18n.t("api_conexion.listo")
            self.status_subtitle.value = I18n.t(
                "api_conexion.verifica_credenciales"
            )
            self.main_button.text = I18n.t("api_conexion.iniciar")
            self.main_button.icon = ft.Icons.PLAY_ARROW
            self.main_button.disabled = False
            self.secondary_button.disabled = False
            self.continue_button.visible = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            
        elif step == 1:  # Procesando
            self.status_icon.name = ft.Icons.HOURGLASS_EMPTY
            self.status_icon.color = ft.Colors.ORANGE_400
            self.status_title.value = I18n.t("api_conexion.procesando_imagen")
            self.status_subtitle.value = message or I18n.t(
                "api_conexion.subiendo_resolviendo"
            )
            self.main_button.text = I18n.t("api_conexion.procesando")
            self.main_button.disabled = True
            self.secondary_button.disabled = True
            self.progress_bar.visible = True
            self.progress_text.visible = True
            self.progress_text.value = message or I18n.t("api_conexion.iniciando")
            self.continue_button.visible = False
            
        elif step == 2:  # Completado
            self.status_icon.name = ft.Icons.CHECK_CIRCLE
            self.status_icon.color = ft.Colors.GREEN_400
            self.status_title.value = I18n.t("api_conexion.completado")
            self.status_subtitle.value = message or I18n.t(
                "api_conexion.procesamiento_exitoso"
            )
            self.main_button.text = I18n.t("api_conexion.completado")
            self.main_button.disabled = True
            self.secondary_button.disabled = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            self.continue_button.visible = True
            
        elif step == -1:  # Error
            self.status_icon.name = ft.Icons.ERROR
            self.status_icon.color = ft.Colors.RED_400
            self.status_title.value = I18n.t("api_conexion.error_procesamiento")
            self.status_subtitle.value = message or I18n.t(
                "api_conexion.error_generico"
            )
            self.main_button.text = I18n.t("api_conexion.reintentar")
            self.main_button.disabled = False
            self.secondary_button.disabled = False
            self.progress_bar.visible = False
            self.progress_text.visible = False
            self.continue_button.visible = False
        
        # Actualizar indicador de pasos
        step_idx = 0 if step == 0 else (1 if step == 1 else (2 if step == 2 else 0))
        self._update_step_indicator(step_idx)
        
        # Forzar actualización completa de UI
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
            self._add_log(I18n.t("api_conexion.api_no_configurada"), ft.Colors.AMBER_400)
            return
        
        self._add_log(I18n.t("api_conexion.api_verificando"))
        self.page.update()
        
        carpeta = ctrl.get_carpeta()
        if not carpeta:
            self._add_log(I18n.t("api_conexion.sin_directorio_sel"), ft.Colors.RED_400)
            self.page.update()
            return
        
        ctrl.setup_output_dir()
        df = ctrl.cargar_csv()
        
        if df is None:
            self._add_log(I18n.t("api_conexion.csv_no_encontrado"), ft.Colors.RED_400)
            self.page.update()
            return
        
        self._fits_path = ctrl.find_first_good_fits(df)
        
        if self._fits_path:
            import os
            self._add_log(
                I18n.t("api_conexion.archivo_listo").format(
                    file=os.path.basename(self._fits_path)
                ),
                ft.Colors.GREEN_400,
            )
            self.file_info.visible = True
            self.file_info.content.controls[1].value = I18n.t(
                "api_conexion.archivo"
            ).format(file=os.path.basename(self._fits_path))
            self.file_info.update()
        else:
            self._add_log(I18n.t("api_conexion.sin_fits_validos"), ft.Colors.RED_400)
        
        self.page.update()
    
    def _start_processing(self, e=None):
        """Inicia el procesamiento de la imagen"""
        if self._processing:
            self._add_log(I18n.t("api_conexion.ya_procesando"), ft.Colors.AMBER_400)
            return
        
        ctrl = self.controller
        
        # Verificar API key
        if not ctrl.get_api_key():
            self._add_log(I18n.t("api_conexion.configura_api"), ft.Colors.AMBER_400)
            return
        
        # Verificar archivo FITS
        if not self._fits_path:
            self._add_log(I18n.t("api_conexion.verifica_primero"), ft.Colors.BLUE_400)
            self._verify_files()
            if not self._fits_path:
                return
        
        self._processing = True
        
        # Limpiar y actualizar UI
        self._clear_log()
        self._add_log(I18n.t("api_conexion.iniciando_proceso"), ft.Colors.BLUE_400)
        self._update_ui_state(1, I18n.t("api_conexion.iniciando"))
        
        def _on_log(msg):
            self._add_log(msg)

            def _apply_progress():
                # En Flet 1.x los controles solo se actualizan desde el
                # executor de la página; _on_log llega del hilo de polling.
                msg_lower = msg.lower()
                if "subiendo" in msg_lower or "upload" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.subiendo_servidor")
                elif "job" in msg_lower and "id" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.en_cola")
                elif "verificando estado" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.resolviendo")
                elif "calibración" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.calculando_calibracion")
                elif "descargando" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.descargando")
                elif "completado" in msg_lower or "éxito" in msg_lower:
                    self.progress_text.value = I18n.t("api_conexion.finalizando")
                self.progress_text.update()
                self.page.update()

            self.page.run_thread(_apply_progress)
        
        def _on_done(ok, err):
            def _finish():
                self._processing = False
                if ok:
                    self._update_ui_state(
                        2, I18n.t("api_conexion.procesamiento_exitoso")
                    )
                    self._add_log(
                        I18n.t("api_conexion.procesamiento_listo"),
                        ft.Colors.GREEN_400,
                    )
                    self._add_log(
                        I18n.t("api_conexion.resultados_listos"),
                        ft.Colors.GREEN_400,
                    )
                else:
                    self._update_ui_state(
                        -1, err or I18n.t("api_conexion.error_procesamiento")
                    )
                    self._add_log(f"❌ Error: {err}", ft.Colors.RED_400)
                self.page.update()

            self.page.run_thread(_finish)
        
        # Iniciar procesamiento en hilo separado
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
        
        # Panel de log con altura fija y scroll
        log_lv = ft.ListView(
            spacing=2,
            height=280,
            padding=ft.Padding.all(8),
            auto_scroll=True,
        )
        self._log_ref = log_lv
        
        log_card = ft.Card(
            content=ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.TERMINAL, color=colors["button_bg"]),
                        ft.Text(
                            I18n.t("api_conexion.registro_actividad"),
                            size=14,
                            weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"],
                        ),
                        ft.Container(expand=True),
                        ft.IconButton(
                            icon=ft.Icons.CLEAR,
                            tooltip=I18n.t("api_conexion.limpiar_registro"),
                            on_click=lambda e: self._clear_log(),
                            icon_size=16,
                        ),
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