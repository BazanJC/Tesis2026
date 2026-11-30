import importlib
import flet as ft

ROUTES = [

    {
        "path": "/",
        "view": "views.pages.bienvenida_view.BienvenidaView",
        "label": "nav.main",
        "icon": ft.Icons.DASHBOARD_OUTLINED,
        "selected_icon": ft.Icons.DASHBOARD,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/seleccion",
        "view": "views.pages.seleccion_view.SeleccionView",
        "label": "nav.images",
        "icon": ft.Icons.IMAGE_SEARCH_OUTLINED,
        "selected_icon": ft.Icons.IMAGE_SEARCH,
        "workflow": "nav.image_workflow",
        "workflow_step": 1,
        "workflow_total": 5,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/clasificacion",
        "view": "views.pages.clasificacion_view.ClasificacionView",
        "label": "Clasificacion",
        "icon": ft.Icons.AUTO_GRAPH,
        "nav_parent": "/seleccion",
        "workflow": "nav.image_workflow",
        "workflow_step": 2,
        "workflow_total": 5,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/validacion",
        "view": "views.pages.validacion_view.ValidacionView",
        "label": "Validacion",
        "icon": ft.Icons.FACT_CHECK_OUTLINED,
        "nav_parent": "/seleccion",
        "workflow": "nav.image_workflow",
        "workflow_step": 3,
        "workflow_total": 5,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/confirmacion",
        "view": "views.pages.confirmacion_view.ConfirmacionView",
        "label": "Confirmacion",
        "icon": ft.Icons.BAR_CHART,
        "nav_parent": "/seleccion",
        "workflow": "nav.image_workflow",
        "workflow_step": 4,
        "workflow_total": 5,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/cabecera",
        "view": "views.pages.cabecera_view.CabeceraView",
        "label": "Cabecera",
        "icon": ft.Icons.EDIT_NOTE,
        "nav_parent": "/seleccion",
        "workflow": "nav.image_workflow",
        "workflow_step": 5,
        "workflow_total": 5,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/api_conexion",
        "view": "views.pages.api_conexion_view.ApiConexionView",
        "label": "nav.astrometry",
        "icon": ft.Icons.MAP_OUTLINED,
        "selected_icon": ft.Icons.MAP,
        "workflow": "nav.astrometry_workflow",
        "workflow_step": 1,
        "workflow_total": 3,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/api_resultados",
        "view": "views.pages.api_resultados_view.ApiResultadosView",
        "label": "Api_resultados",
        "icon": ft.Icons.DATA_USAGE,
        "nav_parent": "/api_conexion",
        "workflow": "nav.astrometry_workflow",
        "workflow_step": 2,
        "workflow_total": 3,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/api_mapas",
        "view": "views.pages.api_mapas_view.ApiMapasView",
        "label": "Api_mapas",
        "icon": ft.Icons.STAR,
        "nav_parent": "/api_conexion",
        "workflow": "nav.astrometry_workflow",
        "workflow_step": 3,
        "workflow_total": 3,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/seleccion_estrellas",
        "view": "views.pages.seleccion_estrellas_view.SeleccionEstrellasView",
        "label": "nav.photometry",
        "icon": ft.Icons.STAR_OUTLINE,
        "selected_icon": ft.Icons.STAR,
        "workflow": "nav.photometry_workflow",
        "workflow_step": 1,
        "workflow_total": 3,
        "show_in_top": True,
        "show_in_bottom": False,
    },
    {
        "path": "/validacion_estrellas",
        "view": "views.pages.validacion_estrellas_view.ValidacionEstrellasView",
        "label": "Validacion_estrellas",
        "icon": ft.Icons.HUB_OUTLINED,
        "nav_parent": "/seleccion_estrellas",
        "workflow": "nav.photometry_workflow",
        "workflow_step": 2,
        "workflow_total": 3,
        "show_in_top": False,
        "show_in_bottom": False,
    },
    {
        "path": "/tracking",
        "view": "views.pages.tracking_view.TrackingView",
        "label": "Tracking",
        "icon": ft.Icons.SHOW_CHART,
        "nav_parent": "/seleccion_estrellas",
        "workflow": "nav.photometry_workflow",
        "workflow_step": 3,
        "workflow_total": 3,
        "show_in_top": False,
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
            def built(page, router):
                view_cls = load_view(path)
                if view_cls is None:
                    # El módulo existe pero no exporta la clase esperada
                    # (o falló el import): evita el TypeError confuso.
                    raise ValueError(
                        f"La vista '{path}' no se encontró o no exporta "
                        f"la clase indicada en configs/routes.py"
                    )
                return view_cls(page, router).render()
            return built
        routes[r["path"]] = create_view_lambda()
    return routes

routes = get_routes()