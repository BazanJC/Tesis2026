import flet as ft
from views.layouts.main_layout import MainLayout
from controllers.cabecera_controller import CabeceraController
from core.i18n import I18n, T, BT
from core import ui_helpers
from configs.theme import get_colors, Sizes


class CabeceraView:
    def __init__(self, page, router):
        self.page        = page
        self.router      = router
        self.controller  = CabeceraController()
        self._edit_mode  = False
        self._edited     = {}
        self._dialog     = None  # Inicializar como None

        # Cargar datos al inicializar
        ok, result = self.controller.inicializar()
        self._header     = self.controller.get_header() if ok else None
        self._error_msg  = "" if ok else str(result)

    # ── Helpers dialog ────────────────────────────────────────
    def _init_dialog(self):
        """Inicializa el diálogo solo cuando se necesita."""
        if self._dialog is None:
            self._dialog = ft.AlertDialog(
                modal=True,
                shape=ft.RoundedRectangleBorder(radius=12),
            )

    def _open_dialog(self, dialog_content=None):
        self._init_dialog()
        if dialog_content:
            self._dialog.title   = dialog_content.get("title")
            self._dialog.content = dialog_content.get("content")
            self._dialog.actions = dialog_content.get("actions")
            self._dialog.actions_alignment = dialog_content.get("actions_alignment", ft.MainAxisAlignment.END)
        ui_helpers.open_dialog(self.page, self._dialog)

    def _close_dialog(self):
        if self._dialog:
            ui_helpers.pop_dialog(self.page, self._dialog)

    def _snackbar(self, msg: str, color=None):
        colors = get_colors(self.page)
        ui_helpers.show_snack(
            self.page, msg, bgcolor=color or colors["button_bg"],
        )

    # ── Construir fila de campo ───────────────────────────────
    def _build_field_row(self, key, header, edit_mode: bool,
                         restricted: list, colors: dict):
        value   = str(header[key])
        comment = str(header.comments[key]) \
                  if key in header.comments else ""
        is_restricted = key in restricted

        if edit_mode:
            val_ctrl = ft.TextField(
                value=value, width=220,
                disabled=is_restricted,
                on_change=lambda e, k=key: self._on_val(k, e.control.value),
                border_color=colors["panel_border"],
                focused_border_color=colors["button_bg"],
                cursor_color=colors["button_bg"],
            )
            com_ctrl = ft.TextField(
                value=comment, width=220,
                on_change=lambda e, k=key: self._on_com(k, e.control.value),
                border_color=colors["panel_border"],
                focused_border_color=colors["button_bg"],
                cursor_color=colors["button_bg"],
            )
            restrict_lbl = ft.Text(
                I18n.t("cabecera.no_modificable"),
                color=ft.Colors.RED_400, size=11, italic=True,
            ) if is_restricted else ft.Text("")
        else:
            val_ctrl     = ft.Text(value, expand=True, selectable=True,
                                   color=colors["text"])
            com_ctrl     = ft.Text(comment, expand=True, selectable=True,
                                   color=colors["text_secondary"])
            restrict_lbl = ft.Text("")

        return ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(key, width=110, weight=ft.FontWeight.BOLD,
                            color=colors["text_primary"]),
                    ft.Text("=", width=18, color=colors["text_primary"]),
                    val_ctrl,
                    restrict_lbl,
                ]),
                ft.Row([
                    ft.Text(I18n.t("cabecera.campo_comentario"), width=110,
                            color=colors["text_secondary"]),
                    com_ctrl,
                ]),
            ]),
            padding=ft.Padding.all(10),
            border_radius=8,
            bgcolor=ft.Colors.with_opacity(0.05, colors["panel_bg"]),
            margin=ft.Margin(left=0, top=0, right=0, bottom=8),
        )

    def _on_val(self, key, val):
        if val.strip():
            self._edited.setdefault(key, {})["value"] = val

    def _on_com(self, key, com):
        self._edited.setdefault(key, {})["comment"] = com

    # ── Rebuild list views ────────────────────────────────────
    def _build_lists(self, edit_mode: bool, colors: dict,
                     lv_principal, lv_completa):
        lv_principal.controls.clear()
        lv_completa.controls.clear()

        if not self._header:
            msg = ft.Text(
                          self._error_msg or I18n.t("cabecera.sin_datos"),
                          color=colors["text_secondary"], size=15)
            lv_principal.controls.append(msg)
            lv_completa.controls.append(msg)
            return

        restricted = self.controller.get_restricted()
        campos     = self.controller.get_campos_interes()

        for key in campos:
            if key in self._header:
                lv_principal.controls.append(
                    self._build_field_row(
                        key, self._header, edit_mode, restricted, colors))

        if not lv_principal.controls:
            lv_principal.controls.append(
                ft.Text(I18n.t("cabecera.sin_campos"),
                        color=colors["text_secondary"]))

        for key in self._header:
            if key:
                lv_completa.controls.append(
                    self._build_field_row(
                        key, self._header, edit_mode, restricted, colors))

    # ── Guardar ───────────────────────────────────────────────
    def _guardar(self, e, lv_p, lv_c, btn_editar,
                 btn_guardar, btn_cancelar, colors):
        if not self._edited:
            self._snackbar(I18n.t("cabecera.sin_cambios"))
            return
        ok, msg = self.controller.guardar_cambios(self._edited)
        self._snackbar(msg,
                       ft.Colors.GREEN_700 if ok else ft.Colors.RED_700)
        if ok:
            self._edited = {}
            self._edit_mode = False
            ok2, result = self.controller.recargar_header()
            if ok2:
                self._header = result
            self._build_lists(False, colors, lv_p, lv_c)
            btn_editar.text    = I18n.t("cabecera.editar")
            btn_editar.icon    = ft.Icons.EDIT
            btn_guardar.visible  = False
            btn_cancelar.visible = False
            self.page.update()

    # ── Cancelar ──────────────────────────────────────────────
    def _cancelar(self, e, lv_p, lv_c, btn_editar,
                  btn_guardar, btn_cancelar, colors):
        self._edited    = {}
        self._edit_mode = False
        self._build_lists(False, colors, lv_p, lv_c)
        btn_editar.text    = I18n.t("cabecera.editar")
        btn_editar.icon    = ft.Icons.EDIT
        btn_guardar.visible  = False
        btn_cancelar.visible = False
        self._snackbar(I18n.t("cabecera.edicion_cancelada"))
        self.page.update()

    # ── Toggle edición ────────────────────────────────────────
    def _toggle_edit(self, e, lv_p, lv_c, btn_editar,
                     btn_guardar, btn_cancelar, colors):
        self._edit_mode = not self._edit_mode
        self._build_lists(self._edit_mode, colors, lv_p, lv_c)
        if self._edit_mode:
            btn_editar.text    = I18n.t("cabecera.modo_edicion")
            btn_editar.icon    = ft.Icons.EDIT_OFF
            btn_guardar.visible  = True
            btn_cancelar.visible = True
        else:
            btn_editar.text    = I18n.t("cabecera.editar")
            btn_editar.icon    = ft.Icons.EDIT
            btn_guardar.visible  = False
            btn_cancelar.visible = False
        self.page.update()

    # ── Dialog agregar campo ──────────────────────────────────
    def _show_agregar(self, e, lv_p, lv_c, colors):
        key_f = ft.TextField(label=I18n.t("cabecera.campo_nombre"),
                             width=320,
                             border_color=colors["panel_border"],
                             focused_border_color=colors["button_bg"])
        val_f = ft.TextField(label=I18n.t("cabecera.campo_valor"),
                             width=320,
                             border_color=colors["panel_border"],
                             focused_border_color=colors["button_bg"])
        com_f = ft.TextField(label=I18n.t("cabecera.campo_comentario"),
                             width=320,
                             border_color=colors["panel_border"],
                             focused_border_color=colors["button_bg"])

        def _agregar(e):
            key = key_f.value.strip().upper()
            val = val_f.value.strip()
            if not key:
                key_f.error_text = I18n.t("cabecera.campo_obligatorio")
                self.page.update()
                return
            if not val:
                val_f.error_text = I18n.t("cabecera.valor_obligatorio")
                self.page.update()
                return
            self._close_dialog()
            ok, msg = self.controller.agregar_campo(
                key, val, com_f.value.strip())
            self._snackbar(msg,
                           ft.Colors.GREEN_700 if ok else ft.Colors.RED_700)
            if ok:
                ok2, result = self.controller.recargar_header()
                if ok2:
                    self._header = result
                self._build_lists(self._edit_mode, colors, lv_p, lv_c)
                self.page.update()

        dialog_content = {
            "title": ft.Text(
                I18n.t("cabecera.agregar_titulo"),
                weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
            "content": ft.Container(
                content=ft.Column([key_f, val_f, com_f],
                                  spacing=16, width=360),
                padding=ft.Padding.all(16),
                bgcolor=colors["background"],
                border_radius=10,
            ),
            "actions": [
                ft.TextButton(I18n.t("cabecera.cancelar_accion"),
                    on_click=lambda e: self._close_dialog(),
                    style=ft.ButtonStyle(color=colors["text_secondary"])),
                ft.TextButton(I18n.t("cabecera.agregar"),
                    on_click=_agregar,
                    style=ft.ButtonStyle(color=colors["button_bg"])),
            ],
            "actions_alignment": ft.MainAxisAlignment.END,
        }
        self._open_dialog(dialog_content)

    # ── Dialog eliminar campo ─────────────────────────────────
    def _show_eliminar(self, e, lv_p, lv_c, colors):
        if not self._header:
            self._snackbar(I18n.t("cabecera.sin_cabecera"))
            return

        restricted = self.controller.get_restricted()
        disponibles = sorted([
            k for k in self._header.keys()
            if k and k not in restricted
        ])

        if not disponibles:
            self._snackbar(I18n.t("cabecera.sin_campos_eliminables"))
            return

        dropdown = ft.Dropdown(
            label=I18n.t("cabecera.seleccionar_campo"),
            width=340,
            options=[ft.dropdown.Option(f) for f in disponibles],
            border_color=colors["panel_border"],
            color=colors["text"],
        )

        def _confirmar(e):
            sel = dropdown.value
            if not sel:
                dropdown.error_text = I18n.t(
                    "cabecera.seleccionar_campo_error"
                )
                self.page.update()
                return

            # Segunda etapa: confirmación
            confirm_content = {
                "title": ft.Text(
                    I18n.t("cabecera.confirmar_titulo"),
                    weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
                "content": ft.Container(
                    content=ft.Column([
                        ft.Text(I18n.t("cabecera.confirmar_msg"),
                                color=colors["text_primary"]),
                        ft.Text(I18n.t("cabecera.campo_seleccionado").format(
                                    field=sel),
                                weight=ft.FontWeight.BOLD,
                                color=colors["text_primary"]),
                        ft.Text(
                            I18n.t("cabecera.valor_seleccionado").format(
                                value=self._header[sel]
                            ),
                            color=colors["text"]),
                        ft.Text(I18n.t("cabecera.no_deshacer"),
                                size=12, color=ft.Colors.RED_400,
                                italic=True),
                    ], spacing=10),
                    padding=ft.Padding.all(16),
                    bgcolor=colors["background"],
                    border_radius=10,
                ),
                "actions": [
                    ft.TextButton(I18n.t("cabecera.cancelar_accion"),
                        on_click=lambda e: self._close_dialog(),
                        style=ft.ButtonStyle(
                            color=colors["text_secondary"])),
                    ft.TextButton(I18n.t("cabecera.eliminar"),
                        on_click=lambda e: self._do_eliminar(
                            sel, lv_p, lv_c, colors),
                        style=ft.ButtonStyle(
                            color=ft.Colors.RED_400)),
                ],
                "actions_alignment": ft.MainAxisAlignment.END,
            }
            self._open_dialog(confirm_content)

        select_content = {
            "title": ft.Text(
                I18n.t("cabecera.eliminar_titulo"),
                weight=ft.FontWeight.BOLD, color=colors["text_primary"]),
            "content": ft.Container(
                content=ft.Column([
                    ft.Text(I18n.t("cabecera.seleccionar_campo_prompt"),
                            color=colors["text_primary"]),
                    dropdown,
                    ft.Text(I18n.t("cabecera.campos_restringidos"),
                            size=11, color=colors["text_secondary"],
                            italic=True),
                ], spacing=14, width=380),
                padding=ft.Padding.all(16),
                bgcolor=colors["background"],
                border_radius=10,
            ),
            "actions": [
                ft.TextButton(I18n.t("cabecera.cancelar_accion"),
                    on_click=lambda e: self._close_dialog(),
                    style=ft.ButtonStyle(color=colors["text_secondary"])),
                ft.TextButton(I18n.t("cabecera.eliminar"),
                    on_click=_confirmar,
                    style=ft.ButtonStyle(color=colors["button_bg"])),
            ],
            "actions_alignment": ft.MainAxisAlignment.END,
        }
        self._open_dialog(select_content)

    def _do_eliminar(self, key, lv_p, lv_c, colors):
        self._close_dialog()
        ok, msg = self.controller.eliminar_campo(key)
        self._snackbar(msg,
                       ft.Colors.GREEN_700 if ok else ft.Colors.RED_700)
        if ok:
            ok2, result = self.controller.recargar_header()
            if ok2:
                self._header = result
            self._build_lists(self._edit_mode, colors, lv_p, lv_c)
            self.page.update()

    # ── Render ────────────────────────────────────────────────
    def render(self):
        colors = get_colors(self.page)

        # ── ListViews de los tabs ──────────────────────────────
        lv_principal = ft.ListView(
            expand=True, spacing=6,
            padding=ft.Padding.all(12), auto_scroll=False)
        lv_completa  = ft.ListView(
            expand=True, spacing=6,
            padding=ft.Padding.all(12), auto_scroll=False)

        self._build_lists(self._edit_mode, colors,
                          lv_principal, lv_completa)

        # ── Info archivo ───────────────────────────────────────
        archivo = self.controller.get_archivo()
        file_info = ft.Text(
            f"{I18n.t('cabecera.archivo')}{archivo}"
            if archivo else I18n.t("cabecera.sin_archivo"),
            size=15, weight=ft.FontWeight.BOLD,
            color=colors["text_primary"],
        )

        # ── Botones de edición ─────────────────────────────────
        btn_editar = ft.FilledTonalButton(
            I18n.t("cabecera.editar"),
            icon=ft.Icons.EDIT,
        )
        btn_guardar = ft.FilledButton(
            I18n.t("cabecera.guardar"),
            icon=ft.Icons.SAVE,
            visible=False,
        )
        btn_cancelar = ft.OutlinedButton(
            I18n.t("cabecera.cancelar"),
            icon=ft.Icons.CANCEL,
            visible=False,
        )
        btn_agregar = ft.FilledTonalButton(
            I18n.t("cabecera.agregar"),
            icon=ft.Icons.ADD,
            on_click=lambda e: self._show_agregar(
                e, lv_principal, lv_completa, colors),
        )
        btn_eliminar = ft.FilledTonalButton(
            I18n.t("cabecera.eliminar"),
            icon=ft.Icons.DELETE,
            on_click=lambda e: self._show_eliminar(
                e, lv_principal, lv_completa, colors),
        )

        btn_editar.on_click = lambda e: self._toggle_edit(
            e, lv_principal, lv_completa,
            btn_editar, btn_guardar, btn_cancelar, colors)
        btn_guardar.on_click = lambda e: self._guardar(
            e, lv_principal, lv_completa,
            btn_editar, btn_guardar, btn_cancelar, colors)
        btn_cancelar.on_click = lambda e: self._cancelar(
            e, lv_principal, lv_completa,
            btn_editar, btn_guardar, btn_cancelar, colors)

        BT.register(btn_editar,   "cabecera.editar")
        BT.register(btn_guardar,  "cabecera.guardar")
        BT.register(btn_cancelar, "cabecera.cancelar")
        BT.register(btn_agregar,  "cabecera.agregar")
        BT.register(btn_eliminar, "cabecera.eliminar")

        panel_botones = ft.Container(
            content=ft.Row(
                [btn_editar, btn_guardar, btn_cancelar,
                 btn_agregar, btn_eliminar],
                spacing=10,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(vertical=10, horizontal=0),
            border_radius=10,
            bgcolor=colors["panel_bg"],
            border=ft.Border.all(1, colors["panel_border"]),
        )

        # ── Tabs manuales ──────────────────────────────────────
        tab_actual   = [0]
        vista_princ  = ft.Container(content=lv_principal, visible=True,
                                    expand=True)
        vista_comp   = ft.Container(content=lv_completa,  visible=False,
                                    expand=True)

        lbl_p = ft.Text(I18n.t("cabecera.tab_principal"), size=13,
                        color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD)
        lbl_c = ft.Text(I18n.t("cabecera.tab_completa"),  size=13,
                        color=ft.Colors.BLUE_300)

        btn_tab_p = ft.Container(
            content=lbl_p, bgcolor=ft.Colors.BLUE_700,
            border_radius=ft.BorderRadius(
                top_left=8, top_right=0,
                bottom_left=8, bottom_right=0),
            padding=ft.Padding.all(10), width=180)
        btn_tab_c = ft.Container(
            content=lbl_c, bgcolor=ft.Colors.BLUE_100,
            border_radius=ft.BorderRadius(
                top_left=0, top_right=8,
                bottom_left=0, bottom_right=8),
            padding=ft.Padding.all(10), width=180)

        def _switch(idx):
            tab_actual[0]     = idx
            vista_princ.visible = (idx == 0)
            vista_comp.visible  = (idx == 1)
            btn_tab_p.bgcolor = (ft.Colors.BLUE_700 if idx == 0
                                 else ft.Colors.BLUE_100)
            btn_tab_c.bgcolor = (ft.Colors.BLUE_700 if idx == 1
                                 else ft.Colors.BLUE_100)
            lbl_p.color = (ft.Colors.WHITE  if idx == 0
                           else ft.Colors.BLUE_300)
            lbl_c.color = (ft.Colors.WHITE  if idx == 1
                           else ft.Colors.BLUE_300)
            lbl_p.weight = (ft.FontWeight.BOLD   if idx == 0
                            else ft.FontWeight.NORMAL)
            lbl_c.weight = (ft.FontWeight.BOLD   if idx == 1
                            else ft.FontWeight.NORMAL)
            self.page.update()

        btn_tab_p.on_click = lambda e: _switch(0)
        btn_tab_c.on_click = lambda e: _switch(1)

        panel_tabs = ft.Container(
            content=ft.Column(
                spacing=0,
                expand=True,
                controls=[
                    ft.Row([btn_tab_p, btn_tab_c], spacing=0),
                    ft.Container(
                        content=ft.Stack(
                            controls=[vista_princ, vista_comp],
                            expand=True,
                        ),
                        expand=True,
                        padding=ft.Padding.all(8),
                        border=ft.Border.all(1, colors["panel_border"]),
                        border_radius=ft.BorderRadius(
                            top_left=0, top_right=8,
                            bottom_left=8, bottom_right=8),
                        bgcolor=colors["background"],
                    ),
                ],
            ),
            expand=True,
        )

        # ── Botón continuar ────────────────────────────────────
        btn_continuar = ft.FilledButton(
            I18n.t("cabecera.continuar"),
            icon=ft.Icons.ARROW_FORWARD,
            on_click=lambda e: self.router.navigate("/api_conexion"),
        )
        BT.register(btn_continuar, "cabecera.continuar")

        # ── Layout principal ───────────────────────────────────
        content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=Sizes.SECTION_SPACING,
            controls=[
                ft.Container(
                    expand=True,
                    content=ft.Column(
                        spacing=10,
                        expand=True,
                        controls=[
                            T("cabecera.titulo",
                              theme_style=ft.TextThemeStyle.HEADLINE_MEDIUM,
                              text_align=ft.TextAlign.CENTER,
                              weight=ft.FontWeight.BOLD,
                              color=colors["text_primary"]),

                            ft.Container(height=4),
                            file_info,
                            ft.Container(height=6),
                            panel_botones,
                            panel_tabs,
                            ft.Container(height=8),

                            ft.Row(
                                alignment=ft.MainAxisAlignment.END,
                                controls=[btn_continuar],
                            ),
                        ],
                    ),
                    padding=ft.Padding.all(Sizes.PAGE_PADDING),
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

        return MainLayout(page=self.page, content=content, router=self.router)