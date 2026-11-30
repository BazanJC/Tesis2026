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

    # ── Estado del campo validado para la siguiente vista ──
    selected_reference_ids = set()
    selected_study_id      = None
    reference_image_path    = ""
    reference_image_name    = ""
    field_catalog_path      = ""
    field_validated         = False
    field_summary           = {}
    tracking_result         = {}

    @classmethod
    def reset_field_state(cls):
        cls.selected_reference_ids = set()
        cls.selected_study_id = None
        cls.reference_image_path = ""
        cls.reference_image_name = ""
        cls.field_catalog_path = ""
        cls.field_validated = False
        cls.field_summary = {}
        cls.tracking_result = {}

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
        print("Memoria del clasificador liberada desde AppState")
        return True