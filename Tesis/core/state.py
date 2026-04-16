import gc

class AppState:
    device              = None
    language            = "es"
    initialized         = False
    current_route       = "/"
    shared_text         = ""
    clasificacion_csv   = ""
    processing_status   = "not_started"
    classifier_instance = None
    classifier_thread   = None
    update_queue        = None

    @classmethod
    def liberar_clasificador(cls):
        """Libera memoria del clasificador. Seguro llamarlo desde cualquier vista."""
        if cls.classifier_thread and cls.classifier_thread.is_alive():
            print("⚠️ No se puede liberar — clasificador en proceso")
            return False

        if cls.classifier_instance is not None:
            try:
                cls.classifier_instance.liberar()
            except Exception as e:
                print(f"Error al liberar clasificador: {e}")
            cls.classifier_instance = None

        cls.classifier_thread = None
        cls.update_queue      = None
        gc.collect()
        print("✅ Memoria del clasificador liberada desde AppState")
        return True