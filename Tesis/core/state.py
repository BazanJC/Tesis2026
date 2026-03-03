class AppState:
    device            = None
    language          = "es"
    initialized       = False
    current_route     = "/"
    # Variables compartidas entre vistas
    shared_text       = ""    # ruta de carpeta seleccionada
    clasificacion_csv = ""    # ruta del CSV generado