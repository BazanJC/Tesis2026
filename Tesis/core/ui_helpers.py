"""Helpers de UI para Flet 1.x.

En Flet >= 1.0 se eliminó ``page.snack_bar`` y ``page.open/close``:
snackbars y diálogos se muestran con ``page.show_dialog(...)`` y
``page.pop_dialog(...)``. Todas las vistas usan estos helpers para
no repetir la lógica ni desviarse por vista.
"""

import flet as ft


def show_snack(page, message: str, bgcolor: str | None = None,
               duration: int = 3000) -> None:
    """Muestra un SnackBar de forma compatible con Flet 1.x."""
    try:
        page.show_dialog(
            ft.SnackBar(
                content=ft.Text(message),
                bgcolor=bgcolor,
                duration=duration,
            ),
        )
    except Exception:
        # Fallback silencioso si la sesión ya no está activa
        pass


def show_snack_ok(page, message: str) -> None:
    show_snack(page, message, bgcolor=ft.Colors.GREEN_700)


def show_snack_warn(page, message: str) -> None:
    show_snack(page, message, bgcolor=ft.Colors.AMBER_700)


def show_snack_error(page, message: str) -> None:
    show_snack(page, message, bgcolor=ft.Colors.RED_700)


def pop_dialog(page, dialog=None) -> None:
    """Cierra un diálogo en Flet 1.x.

    Al pasar ``dialog`` se cierra de forma dirigida (``open=False`` +
    ``update``, el mismo mecanismo interno de ``Page.pop_dialog``), lo
    que evita cerrar por accidente otro diálogo abierto encima (p. ej.
    un SnackBar a mitad de su animación). Sin ``dialog`` delega en
    ``Page.pop_dialog()`` (topmost). Si el diálogo ya está cerrado, no
    hace nada.
    """
    if dialog is None:
        try:
            page.pop_dialog()
        except Exception:
            pass
        return
    if not getattr(dialog, "open", False):
        return
    try:
        dialog.open = False
        dialog.update()
    except Exception:
        try:
            page.pop_dialog()
        except Exception:
            pass


def open_dialog(page, dialog) -> None:
    """Muestra un diálogo (AlertDialog/BottomSheet) en Flet 1.x.

    Si el diálogo seguía montado en la pila (cierre a mitad de la
    animación de dismiss), lo remueve y reintenta una vez.
    """
    try:
        page.show_dialog(dialog)
    except RuntimeError:
        try:
            page.pop_dialog()
        except Exception:
            return
        try:
            page.show_dialog(dialog)
        except Exception:
            pass
    except Exception:
        pass
