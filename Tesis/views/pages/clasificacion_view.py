import flet as ft
import threading
import queue as queue_module
import asyncio
from views.layouts.main_layout import MainLayout
from controllers.clasificacion_controller import ClasificacionController
from core.i18n import I18n, T, BT
from configs.theme import get_colors, Sizes


class ClasificacionView:
    def __init__(self, page, router):
        self.page       = page
        self.router     = router
        self.controller = ClasificacionController()
        self._poll_activo = False
        self._poll_task = None

    def render(self):
        colors = get_colors(self.page)

        # ── ProgressBar ───────────────────────────────────────
        progress_bar = ft.ProgressBar(
            value=1.0 if self.controller.ya_procesado() else None,
            color=colors["icon_color"],
            bgcolor=colors["panel_border"],
            expand=True,
        )

        # ── Textos de estado ──────────────────────────────────
        if self.controller.ya_procesado():
            txt_progreso = ft.Text(
                I18n.t("clasificacion.ya_completado"),
                size=Sizes.BODY_SIZE,
                text_align=ft.TextAlign.CENTER,
                color=colors["success_color"],
            )
            txt_resultado = ft.Text(
                f"{I18n.t('clasificacion.completado')}{self.controller.get_csv()}",
                size=Sizes.BODY_SIZE,
                text_align=ft.TextAlign.CENTER,
                selectable=True,
                color=colors["success_color"],
            )
        elif self.controller.en_proceso():
            txt_progreso = ft.Text(
                I18n.t("clasificacion.en_curso"),
                size=Sizes.BODY_SIZE,
                text_align=ft.TextAlign.CENTER,
                color=colors["text_secondary"],
            )
            txt_resultado = ft.Text(
                "", size=Sizes.BODY_SIZE,
                color=colors["text_secondary"],
            )
        else:
            txt_progreso = ft.Text(
                I18n.t("clasificacion.preparando"),
                size=Sizes.BODY_SIZE,
                text_align=ft.TextAlign.CENTER,
                color=colors["text_secondary"],
            )
            txt_resultado = ft.Text(
                "", size=Sizes.BODY_SIZE,
                color=colors["text_secondary"],
            )

        # ── Botones ───────────────────────────────────────────
        btn_continuar = ft.FilledButton(
            I18n.t("clasificacion.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            disabled=not self.controller.ya_procesado(),
            on_click=lambda e: self.router.navigate("/validacion"),
        )
        BT.register(btn_continuar, "clasificacion.continuar")

        btn_liberar = ft.OutlinedButton(
            "Liberar memoria",
            icon=ft.Icons.MEMORY,
            visible=self.controller.ya_procesado(),
            on_click=self._liberar_memoria,
        )

        # ── Cola UI + polling asíncrono ───────────────────────────
        carpeta = self.controller.get_carpeta()

        if (carpeta
                and not self.controller.ya_procesado()
                and not self.controller.en_proceso()
                and not self.controller.thread_vivo()
                and not self._poll_activo):

            txt_progreso.value = f"Carpeta: {carpeta} — Iniciando..."
            
            # Forzar actualización inicial
            self.page.update()

            cola_ui   = queue_module.Queue()
            procesando = [True]
            self._poll_activo = True

            # Callbacks — solo ponen en cola_ui
            def on_progress(value, message):
                cola_ui.put(("progress", value, message))

            def on_done(csv_path, total):
                cola_ui.put(("done", csv_path, total))

            def on_error(mensaje):
                cola_ui.put(("error", mensaje, None))

            # Función de polling asíncrona
            async def poll_updates():
                """Actualiza la UI desde la cola usando el loop asíncrono de Flet"""
                while procesando[0] and self._poll_activo:
                    hubo_cambio = False
                    
                    # Procesar todos los mensajes pendientes
                    while not cola_ui.empty():
                        try:
                            tipo, a, b = cola_ui.get_nowait()
                            hubo_cambio = True
                            
                            if tipo == "progress":
                                if a is not None:
                                    progress_bar.value = a
                                if b:
                                    txt_progreso.value = b
                                    
                            elif tipo == "done":
                                progress_bar.value     = 1.0
                                txt_progreso.value     = I18n.t("clasificacion.ya_completado")
                                txt_resultado.value    = f"{I18n.t('clasificacion.completado')}{a}"
                                txt_resultado.color    = colors["success_color"]
                                btn_continuar.disabled = False
                                btn_liberar.visible    = True
                                procesando[0]          = False
                                
                            elif tipo == "error":
                                progress_bar.value  = 1.0
                                txt_resultado.value = f"❌ {a}"
                                txt_resultado.color = colors["error_color"]
                                procesando[0]       = False
                                
                        except queue_module.Empty:
                            break
                    
                    # Actualizar UI si hubo cambios (usando update normal)
                    if hubo_cambio:
                        try:
                            # Forzar actualización en el hilo principal
                            self.page.update()
                        except Exception as e:
                            print(f"Error actualizando UI: {e}")
                    
                    # Esperar antes de la siguiente iteración
                    await asyncio.sleep(0.1)
                
                self._poll_activo = False
                print("Polling finalizado")

            # Iniciar el procesamiento en hilo separado
            print(f"Iniciando procesamiento asíncrono para carpeta: {carpeta}")
            self.controller.procesar_async(
                carpeta,
                on_progress=on_progress,
                on_done=on_done,
                on_error=on_error,
            )
            
            # Iniciar el polling como tarea asíncrona de Flet
            self._poll_task = self.page.run_task(poll_updates)
            print("Tarea de polling iniciada")

        # ── Panel instrucciones ───────────────────────────────
        panel_instrucciones = ft.Container(
            content=ft.Column(
                spacing=5,
                controls=[
                    ft.Text(
                        I18n.t("clasificacion.instrucciones"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"],
                    ),
                    ft.Divider(color=colors["panel_border"]),
                    ft.Text(
                        I18n.t("clasificacion.instrucciones_texto"),
                        size=Sizes.BODY_SIZE,
                        text_align=ft.TextAlign.START,
                        selectable=True,
                        color=colors["text"],
                    ),
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Panel estado ──────────────────────────────────────
        panel_estado = ft.Container(
            content=ft.Column(
                spacing=10,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        I18n.t("clasificacion.estado"),
                        weight=ft.FontWeight.BOLD,
                        size=Sizes.SUBTITLE_SIZE,
                        color=colors["text_secondary"],
                    ),
                    ft.Divider(color=colors["panel_border"]),
                    progress_bar,
                    txt_progreso,
                    txt_resultado,
                ],
            ),
            padding=ft.Padding.all(Sizes.CARD_PADDING),
            border_radius=Sizes.CARD_RADIUS,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
            expand=True,
        )

        # ── Layout principal ──────────────────────────────────
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.START,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        alignment=ft.MainAxisAlignment.START,
                        spacing=15,
                        controls=[
                            T("clasificacion.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_LARGE,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),

                            ft.Container(height=10),

                            T("clasificacion.subtitulo",
                              text_align=ft.TextAlign.CENTER,
                              size=Sizes.BODY_SIZE,
                              color=colors["text_secondary"]),

                            ft.Container(height=20),
                            panel_instrucciones,
                            panel_estado,
                            ft.Container(height=20),

                            ft.Row(
                                alignment=ft.MainAxisAlignment.CENTER,
                                spacing=20,
                                controls=[btn_liberar, btn_continuar],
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
                ),
            ],
        )

        return MainLayout(page=self.page, content=content, router=self.router)

    def _liberar_memoria(self, e):
        """Libera la memoria del clasificador"""
        ok = self.controller.liberar_memoria()
        
        # Si hay una tarea de polling activa, detenerla
        if self._poll_task and self._poll_activo:
            self._poll_activo = False
            self._poll_task = None
        
        self.page.snack_bar = ft.SnackBar(
            content=ft.Text(
                "✅ Memoria liberada correctamente"
                if ok else
                "⚠️ No se puede liberar — proceso en curso"
            ),
            bgcolor=ft.Colors.GREEN_700 if ok else ft.Colors.ORANGE_700,
        )
        self.page.snack_bar.open = True
        self.page.update()
    
    def __del__(self):
        """Limpieza al destruir la vista"""
        if self._poll_task and self._poll_activo:
            self._poll_activo = False