import threading
import queue
from core.state import AppState


class ClasificacionController:
    def __init__(self, model=None):
        self.model = model

    def get_title(self):
        return "Clasificación"

    def get_carpeta(self) -> str:
        return AppState.shared_text or ""

    def get_csv(self) -> str:
        return AppState.clasificacion_csv or ""

    def set_csv(self, path: str):
        AppState.clasificacion_csv = path

    def get_status(self) -> str:
        return AppState.processing_status

    def set_status(self, status: str):
        AppState.processing_status = status

    def ya_procesado(self) -> bool:
        return (
            AppState.processing_status == "completed"
            and bool(AppState.clasificacion_csv)
        )

    def en_proceso(self) -> bool:
        return AppState.processing_status == "in_progress"

    def thread_vivo(self) -> bool:
        t = AppState.classifier_thread
        return t is not None and t.is_alive()

    def liberar_memoria(self) -> bool:
        if self.en_proceso():
            return False
        return AppState.liberar_clasificador()

    def procesar_async(self, carpeta: str, on_progress, on_done, on_error):
        """
        Lanza el clasificador en un thread separado.
        on_progress, on_done, on_error son callbacks que
        simplemente ponen mensajes en una cola — la vista
        los consume con su propio timer.
        """
        if self.thread_vivo():
            on_error("El procesamiento ya está en curso")
            return

        cola = queue.Queue()
        AppState.update_queue = cola

        def _run():
            try:
                from services.clasificador_fits import FitsClassifier

                if AppState.classifier_instance is None:
                    cola.put(("progress", None, "Cargando modelo ML..."))
                    AppState.classifier_instance = FitsClassifier()

                clf = AppState.classifier_instance
                self.set_status("in_progress")

                def _progress(value, message):
                    cola.put(("progress", value, message))

                resultados = clf.procesar_directorio(
                    carpeta,
                    callback_progreso=_progress,
                )

                if resultados:
                    csv_path = clf.guardar_resultados_csv(resultados)
                    if csv_path:
                        self.set_csv(csv_path)
                        self.set_status("completed")
                        clf.liberar()
                        AppState.classifier_instance = None
                        cola.put(("done", csv_path, len(resultados)))
                    else:
                        self.set_status("failed")
                        clf.liberar()
                        AppState.classifier_instance = None
                        cola.put(("error", "Error al guardar el CSV", None))
                else:
                    self.set_status("failed")
                    clf.liberar()
                    AppState.classifier_instance = None
                    cola.put(("error", "No se encontraron archivos FITS", None))

            except Exception as ex:
                self.set_status("failed")
                if AppState.classifier_instance:
                    try:
                        AppState.classifier_instance.liberar()
                    except Exception:
                        pass
                    AppState.classifier_instance = None
                cola.put(("error", str(ex), None))

            finally:
                cola.put(("fin", None, None))

        # ── Thread de procesamiento ───────────────────────────
        t = threading.Thread(target=_run, daemon=True)
        AppState.classifier_thread = t
        t.start()

        # ── Thread de despacho — solo pone en callbacks ───────
        def _dispatch():
            while True:
                try:
                    msg = cola.get(timeout=0.2)
                except queue.Empty:
                    if not t.is_alive() and cola.empty():
                        break
                    continue

                tipo, a, b = msg

                if tipo == "progress":
                    on_progress(a, b)
                elif tipo == "done":
                    on_done(a, b)
                    break
                elif tipo == "error":
                    on_error(a)
                    break
                elif tipo == "fin":
                    break

        threading.Thread(target=_dispatch, daemon=True).start()