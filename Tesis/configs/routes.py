import flet as ft
import importlib

ROUTES = [

    {
        "path": "/",
        "view": "views.pages.bienvenida_view.BienvenidaView",
        "label": "Bienvenida",
        "icon": ft.Icons.DASHBOARD,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/seleccion",
        "view": "views.pages.seleccion_view.SeleccionView",
        "label": "Seleccion",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/clasificacion",
        "view": "views.pages.clasificacion_view.ClasificacionView",
        "label": "Clasificacion",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/validacion",
        "view": "views.pages.validacion_view.ValidacionView",
        "label": "Validacion",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/confirmacion",
        "view": "views.pages.confirmacion_view.ConfirmacionView",
        "label": "Confirmacion",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/cabecera",
        "view": "views.pages.cabecera_view.CabeceraView",
        "label": "Cabecera",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
        {
        "path": "/api_conexion",
        "view": "views.pages.api_conexion_view.ApiConexionView",
        "label": "Api_conexion",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
            {
        "path": "/api_resultados",
        "view": "views.pages.api_resultados_view.ApiResultadosView",
        "label": "Api_resultados",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
                {
        "path": "/api_mapas",
        "view": "views.pages.api_mapas_view.ApiMapasView",
        "label": "Api_mapas",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },
                    {
        "path": "/seleccion_estrellas",
        "view": "views.pages.seleccion_estrellas_view.SeleccionEstrellasView",
        "label": "Seleccion_estrellas",
        "icon": ft.Icons.CHEVRON_RIGHT,
        "show_in_top": True,
        "show_in_bottom": False,
    },


    
]

def load_view(view_path: str):
    module_name, class_name = view_path.rsplit(".", 1)
    try:
        module = importlib.import_module(module_name)
        return getattr(module, class_name)
    except (ImportError, AttributeError) as e:
        print(f"Error al cargar view {view_path}: {e}")
        return None

def get_routes():
    routes = {}
    for r in ROUTES:
        def create_view_lambda(path=r["view"]):
            return lambda page, router: load_view(path)(page, router).render()
        routes[r["path"]] = create_view_lambda()
    return routes

routes = get_routes()