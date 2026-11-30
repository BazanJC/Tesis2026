"""Curva de luz fotométrica: puntos de la estrella de estudio en el tiempo.

Un único módulo con dos salidas que comparten datos, colores y convenciones:

* ``build_matplotlib_figure`` / ``render_png`` -> PNG estático (app y PDF).
  No necesita Chrome/Kaleido.
* ``build_plotly_figure`` / ``save_plotly_html`` -> HTML interactivo.

Magnitud a graficar (``quantity``):
  - ``"mag"``  (por defecto): magnitud diferencial vs. MJD, eje Y INVERTIDO
    (lo más brillante arriba), como en las curvas de luz de la AAVSO.
  - ``"flux"``: flujo neto integrado (ADU), eje Y normal.
Si algún punto no tiene MJD se usa el índice del fotograma (orden cronológico).

Solo puntos por defecto (``error_bars=False``): con muchos datos las barras de
error se solapan. El error mediano va en el subtítulo y el error de cada punto
en el tooltip del HTML. Con ``error_bars=True`` se dibujan barras de 1σ.

Entrada: lista de dicts del servicio con ``frame, category, mjd, mag,
mag_error, flux`` (el resto se ignora).
"""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass, field
from statistics import median, pstdev

# ----------------------------------------------------------------------------
# Estilo compartido (alineado con las tablas de la app y del informe PDF)
# ----------------------------------------------------------------------------
GOOD = {"buenas", "buena", "good", "good_frames"}
POOR = {
    "borrosas", "borrosa", "malas", "mala", "sin_estrellas",
    "blurred", "bad", "poor",
}

INK = "#17324d"        # azul marino del informe
MUTED = "#51627a"
GRID = "#E3E7EC"
AXIS = "#9AA5B1"
REF = "#1E5AA8"        # mediana / banda σ
TREND = "#37474F"

FIGSIZE = (11.0, 5.4)
ASPECT = FIGSIZE[1] / FIGSIZE[0]   # alto/ancho, útil para insertar en el PDF
DIFF_FIGSIZE = (11.0, 9.6)         # curva diferencial de dos paneles
DIFF_ASPECT = DIFF_FIGSIZE[1] / DIFF_FIGSIZE[0]

# La app dibuja antes el mapa del campo con ``dark_background`` sobre los
# rcParams globales de matplotlib. Sin este contexto, las figuras nuevas
# heredarían ejes negros y texto claro. Aquí se fija un tema claro explícito.
PLOT_RC = {
    "axes.facecolor": "white",
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
    "axes.edgecolor": AXIS,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "text.color": INK,
    "xtick.color": INK,
    "ytick.color": INK,
    "grid.color": GRID,
    "legend.facecolor": "white",
    "legend.edgecolor": GRID,
    "legend.labelcolor": INK,
    "axes.grid": False,
}

# Serie por estrella (panel de estabilidad). El orden no es semántico: solo
# busca colores distinguibles cuando hay varias referencias.
SERIES_COLORS = (
    "#1565C0", "#2E7D32", "#C62828", "#6A1B9A", "#00838F",
    "#AD1457", "#EF6C00", "#4E342E", "#283593", "#00695C",
)

# categoría -> (color, marcador matplotlib, símbolo plotly)
STYLE = {
    "good": ("#1B7F3B", "o", "circle"),
    "poor": ("#D97A00", "D", "diamond"),
    "other": ("#607D8B", "s", "square"),
}

QUANTITIES = {
    "mag": {"key": "mag", "invert": True, "unit": "mag", "fmt": ".3f",
            "ylabel": "y_mag", "title": "title_mag"},
    "flux": {"key": "flux", "invert": False, "unit": "ADU", "fmt": ",.0f",
             "ylabel": "y_flux", "title": "title_flux"},
}

DEFAULT_LABELS = {
    "title_mag": "Curva de luz",
    "title_flux": "Curva de luz instrumental",
    "x_mjd": "MJD (días)",
    "x_index": "Índice del fotograma (orden cronológico)",
    "y_mag": "Magnitud diferencial",
    "y_flux": "Flujo neto integrado (ADU)",
    "good": "Buenas",
    "poor": "Borrosas",
    "other": "Sin clasificar",
    "median": "Mediana",
    "sigma": "Dispersión ±1σ",
    "trend": "Tendencia (mediana móvil)",
    "n_points": "{n} mediciones",
    "n_missing": "{n} sin medición",
    "median_value": "mediana = {v}",
    "scatter": "σ = {v}",
    "err_median": "error mediano = {v}",
    "diff_title": "Curva de luz diferencial",
    "diff_series_title": "Estabilidad de las estrellas del campo",
    "diff_series_ylabel": "m − mediana (mag)",
    "diff_study": "Estrella de estudio",
    "diff_reference": "Referencia {id}",
    "diff_no_series": "Sin mediciones individuales por estrella",
}


def _marker_size(n: int) -> float:
    """Tamaño de punto (pt) según la cantidad de datos."""
    for limit, size in ((60, 7.0), (150, 5.6), (400, 4.6), (1000, 3.8)):
        if n <= limit:
            return size
    return 3.2


def _marker_alpha(n: int) -> float:
    """Con muchos puntos, las zonas densas se ven más intensas."""
    for limit, alpha in ((60, 0.95), (150, 0.85), (400, 0.75), (1000, 0.65)):
        if n <= limit:
            return alpha
    return 0.55


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


@dataclass
class LightCurveData:
    quantity: str = "mag"
    x_is_mjd: bool = True
    groups: dict = field(default_factory=lambda: {"good": [], "poor": [], "other": []})
    n_total: int = 0
    n_valid: int = 0
    center: float | None = None      # mediana de la magnitud graficada
    sigma: float | None = None
    err_median: float | None = None  # solo para "mag"
    trend: list = field(default_factory=list)  # [(x, valor_suavizado)]

    @property
    def all_points(self):
        return [p for items in self.groups.values() for p in items]


def prepare_data(rows: list[dict], smooth: bool = True,
                 quantity: str = "mag") -> LightCurveData:
    """Filtra filas válidas, agrupa por categoría y calcula estadísticos."""
    spec = QUANTITIES[quantity]
    data = LightCurveData(quantity=quantity, n_total=len(rows))

    candidates = [(i, r) for i, r in enumerate(rows) if _finite(r.get(spec["key"]))]
    # MJD solo si TODOS los puntos lo tienen; si no, índice cronológico.
    data.x_is_mjd = bool(candidates) and all(_finite(r.get("mjd")) for _, r in candidates)

    for index, row in candidates:
        category = str(row.get("category") or "").strip().casefold()
        key = "good" if category in GOOD else "poor" if category in POOR else "other"
        err = row.get("mag_error") if quantity == "mag" else None
        data.groups[key].append({
            "frame": str(row.get("frame", "")),
            "x": float(row["mjd"]) if data.x_is_mjd else float(index),
            "y": float(row[spec["key"]]),
            "err": float(err) if _finite(err) else 0.0,
        })

    points = sorted(data.all_points, key=lambda p: p["x"])
    data.n_valid = len(points)
    if not points:
        return data

    values = [p["y"] for p in points]
    errs = [p["err"] for p in points if p["err"] > 0]
    data.center = median(values)
    data.sigma = pstdev(values) if len(values) > 1 else 0.0
    data.err_median = median(errs) if errs else None

    if smooth and len(points) >= 7:
        half = max(1, min(15, len(points) // 25))  # ventana = 2*half+1
        for i, p in enumerate(points):
            data.trend.append(
                (p["x"], median(values[max(0, i - half): i + half + 1]))
            )
    return data


def _labels(labels: dict | None) -> dict:
    merged = dict(DEFAULT_LABELS)
    if labels:
        merged.update(labels)
    return merged


def _y_limits(data: LightCurveData, error_bars: bool) -> tuple[float, float]:
    """(inferior, superior) del eje Y, con margen; invertido si es magnitud."""
    pts = data.all_points
    err = (lambda p: p["err"]) if error_bars else (lambda p: 0.0)
    lo = min(p["y"] - err(p) for p in pts)
    hi = max(p["y"] + err(p) for p in pts)
    pad = max((hi - lo) * 0.12, 1e-6 if data.quantity == "flux" else 0.01)
    lo, hi = lo - pad, hi + pad
    return (hi, lo) if QUANTITIES[data.quantity]["invert"] else (lo, hi)


def _x_decimals(data: LightCurveData) -> int:
    xs = [p["x"] for p in data.all_points]
    span = max(xs) - min(xs) if len(xs) > 1 else 1.0
    if not data.x_is_mjd:
        return 0
    for limit, decimals in ((0.5, 3), (5, 2), (50, 1)):
        if span < limit:
            return decimals
    return 0


def _title(L: dict, quantity: str, title: str | None) -> str:
    return title or L[QUANTITIES[quantity]["title"]]


def _subtitle(data: LightCurveData, L: dict, subtitle: str | None) -> str:
    spec = QUANTITIES[data.quantity]
    fmt = lambda v: f"{v:{spec['fmt']}} {spec['unit']}"
    parts = [L["n_points"].format(n=data.n_valid)]
    if data.n_total - data.n_valid > 0:
        parts.append(L["n_missing"].format(n=data.n_total - data.n_valid))
    if data.center is not None:
        parts.append(L["median_value"].format(v=fmt(data.center)))
    if data.sigma is not None:
        parts.append(L["scatter"].format(v=fmt(data.sigma)))
    if data.err_median is not None:
        parts.append(L["err_median"].format(v=f"{data.err_median:.3f} mag"))
    text = "  ·  ".join(parts)
    return f"{subtitle}\n{text}" if subtitle else text


# ----------------------------------------------------------------------------
# Matplotlib (PNG para la app y el PDF)
# ----------------------------------------------------------------------------
def _draw_points(ax, data: LightCurveData, L: dict, error_bars: bool) -> list:
    """Dibuja mediana, banda, puntos y tendencia. Devuelve los handles de leyenda."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    handles = []
    if data.n_valid > 1:
        if data.sigma:
            ax.axhspan(data.center - data.sigma, data.center + data.sigma,
                       color=REF, alpha=0.08, lw=0, zorder=1)
            handles.append(Patch(facecolor=REF, alpha=0.18, label=L["sigma"]))
        ax.axhline(data.center, color=REF, lw=1.2, ls="--", alpha=0.85, zorder=2)
        handles.append(Line2D([0], [0], color=REF, lw=1.2, ls="--", label=L["median"]))

    ms = _marker_size(data.n_valid)
    alpha = _marker_alpha(data.n_valid)
    edge = "white" if data.n_valid <= 150 else "none"
    legend_items = {}
    for key in ("other", "poor", "good"):          # las buenas quedan encima
        items = data.groups[key]
        if not items:
            continue
        color, marker, _ = STYLE[key]
        xs, ys = [p["x"] for p in items], [p["y"] for p in items]
        if error_bars:
            ax.errorbar(xs, ys, yerr=[p["err"] for p in items], fmt=marker, ms=ms,
                        color=color, mec=edge, mew=0.6, ecolor=color,
                        elinewidth=0.9, capsize=2, capthick=0.9, alpha=alpha, zorder=4)
        else:
            ax.plot(xs, ys, linestyle="none", marker=marker, ms=ms, color=color,
                    mfc=color, mec=edge, mew=0.6, alpha=alpha, zorder=4)
        legend_items[key] = Line2D(
            [0], [0], marker=marker, color=color, mfc=color, mec=edge, mew=0.6,
            ms=max(ms, 6.5), lw=0, label=f"{L[key]} ({len(items)})")
    handles.extend(legend_items[k] for k in ("good", "poor", "other") if k in legend_items)

    if data.trend:
        ax.plot([t[0] for t in data.trend], [t[1] for t in data.trend],
                color=TREND, lw=1.5, alpha=0.75, zorder=3, solid_capstyle="round")
        handles.append(Line2D([0], [0], color=TREND, lw=1.5, alpha=0.75,
                              label=L["trend"]))
    return handles


def _apply_axis_style(ax, data: LightCurveData, L: dict, ylabel: str,
                      x_label: bool = True) -> None:
    """Formato de ejes compartido por las dos figuras."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    if data.x_is_mjd:
        decimals = _x_decimals(data)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.{decimals}f}"))
    else:
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    if x_label:
        ax.set_xlabel(L["x_mjd" if data.x_is_mjd else "x_index"],
                      fontsize=11, color=INK, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=11, color=INK, labelpad=8)
    ax.tick_params(colors=INK, labelsize=9.5, length=4, color=AXIS)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)


def build_matplotlib_figure(
    rows: list[dict],
    title: str | None = None,
    subtitle: str | None = None,
    labels: dict | None = None,
    figsize: tuple[float, float] = FIGSIZE,
    smooth: bool = True,
    error_bars: bool = False,
    quantity: str = "mag",
):
    """``matplotlib.figure.Figure`` (sin pyplot: seguro en hilos) o ``None``."""
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter

    L = _labels(labels)
    spec = QUANTITIES[quantity]
    data = prepare_data(rows, smooth=smooth, quantity=quantity)
    if not data.n_valid:
        return None
    error_bars = error_bars and quantity == "mag"

    fig = Figure(figsize=figsize, facecolor="white", layout="constrained")
    ax = fig.add_subplot(111, facecolor="white")

    handles = _draw_points(ax, data, L, error_bars)
    ax.set_ylim(*_y_limits(data, error_bars))      # magnitud: brillante arriba
    if quantity == "flux":
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.margins(x=0.04)
    _apply_axis_style(ax, data, L, L[spec["ylabel"]])

    fig.suptitle(_title(L, quantity, title), x=0.01, ha="left",
                 fontsize=14.5, fontweight="bold", color=INK)
    ax.set_title(_subtitle(data, L, subtitle), loc="left",
                 fontsize=9.5, color=MUTED, pad=8)
    fig.legend(handles=handles, loc="outside lower center",
               ncol=min(len(handles), 5), frameon=False, fontsize=9.5,
               labelcolor=INK, handletextpad=0.5, columnspacing=1.6)
    return fig


def _star_series(
    measurements: list[dict] | None,
    x_by_frame: dict,
    study_id: int | None,
) -> list[tuple[int, list[tuple[float, float]]]]:
    """Agrupa las mediciones por estrella y las ordena por rol."""
    groups: dict[int, list[tuple[float, float]]] = {}
    is_reference: dict[int, bool] = {}
    for row in measurements or []:
        star_id = row.get("star_id")
        mag = row.get("mag_instrumental")
        if star_id is None or not _finite(mag):
            continue
        # El panel compara la estrella de estudio con las de referencia; el
        # resto del campo solo añadiría ruido visual.
        if not row.get("is_study") and not row.get("is_reference"):
            continue
        x = x_by_frame.get(str(row.get("frame", "")))
        if x is None:
            continue
        star_id = int(star_id)
        groups.setdefault(star_id, []).append((float(x), float(mag)))
        is_reference[star_id] = (
            is_reference.get(star_id, False) or bool(row.get("is_reference"))
        )
    if not groups:
        return []

    order = []
    if study_id in groups:
        order.append(int(study_id))
    order += sorted(
        sid for sid in groups if sid not in order and is_reference.get(sid)
    )
    order += sorted(sid for sid in groups if sid not in order)
    return [(sid, sorted(groups[sid])) for sid in order]


def _draw_series(ax, series, data: LightCurveData, L: dict, study_id: int | None) -> list:
    """Panel inferior: magnitud instrumental relativa a la mediana de cada estrella."""
    from matplotlib.lines import Line2D

    ax.axhline(0.0, color=REF, lw=1.0, ls="--", alpha=0.8, zorder=2)
    handles = []
    for index, (star_id, points) in enumerate(series):
        values = [point[1] for point in points]
        center = median(values)
        deviations = [value - center for value in values]
        sigma = pstdev(deviations) if len(deviations) > 1 else 0.0
        is_study = star_id == study_id
        color = INK if is_study else SERIES_COLORS[
            index % len(SERIES_COLORS)
        ]
        size = 5.4 if is_study else 3.6
        ax.plot(
            [point[0] for point in points], deviations, linestyle="none",
            marker="o", ms=size, color=color,
            mec="white" if is_study else "none", mew=0.5,
            alpha=0.95 if is_study else 0.8,
            zorder=5 if is_study else 4,
        )
        name = L["diff_study"] if is_study else L["diff_reference"].format(id=star_id)
        handles.append(Line2D(
            [0], [0], marker="o", color=color, lw=0, ms=max(size, 6.0),
            label=f"{name} · σ = {sigma:.3f} mag",
        ))
    return handles


def build_differential_figure(
    rows: list[dict],
    measurements: list[dict] | None = None,
    study_id: int | None = None,
    title: str | None = None,
    subtitle: str | None = None,
    labels: dict | None = None,
    figsize: tuple[float, float] = DIFF_FIGSIZE,
    smooth: bool = True,
):
    """Figura de dos paneles: curva diferencial y estabilidad por estrella.

    El panel superior reproduce la curva de luz diferencial (Δm contra el
    tiempo, con mediana y dispersión). El inferior muestra, para la estrella de
    estudio y cada referencia, la magnitud instrumental menos su mediana, de
    modo que la dispersión de cada serie mide su estabilidad. Devuelve ``None``
    si no hay ninguna medición válida.
    """
    from matplotlib.figure import Figure

    L = _labels(labels)
    data = prepare_data(rows, smooth=smooth, quantity="mag")
    if not data.n_valid:
        return None

    fig = Figure(figsize=figsize, facecolor="white", layout="constrained")
    ax_top, ax_bottom = fig.subplots(
        2, 1, height_ratios=(1.3, 1.0), sharex=True,
    )
    ax_top.set_facecolor("white")
    ax_bottom.set_facecolor("white")

    handles = _draw_points(ax_top, data, L, error_bars=False)
    ax_top.set_ylim(*_y_limits(data, error_bars=False))
    ax_top.margins(x=0.04)
    _apply_axis_style(ax_top, data, L, L["y_mag"], x_label=False)
    ax_top.legend(
        handles=handles, loc="best", ncol=2, fontsize=8.2, labelcolor=INK,
        frameon=True, facecolor="white", edgecolor=GRID, framealpha=0.92,
    )

    x_by_frame: dict = {}
    for point in data.all_points:
        x_by_frame.setdefault(point["frame"], point["x"])
    series = _star_series(measurements, x_by_frame, study_id)

    if series:
        series_handles = _draw_series(ax_bottom, series, data, L, study_id)
        ax_bottom.margins(x=0.04, y=0.18)
        _apply_axis_style(ax_bottom, data, L, L["diff_series_ylabel"])
        fig.legend(
            handles=series_handles, loc="outside lower center",
            ncol=min(len(series_handles), 4), frameon=False, fontsize=8.4,
            labelcolor=INK, handletextpad=0.5, columnspacing=1.4,
        )
    else:
        ax_bottom.axis("off")
        ax_bottom.text(0.5, 0.5, L["diff_no_series"], ha="center", va="center",
                       transform=ax_bottom.transAxes, fontsize=10, color=MUTED)

    fig.suptitle(title or L["diff_title"], x=0.01, ha="left",
                 fontsize=14.5, fontweight="bold", color=INK)
    ax_top.set_title(f"(a) {_subtitle(data, L, subtitle)}", loc="left",
                     fontsize=9.5, color=MUTED, pad=8)
    if series:
        ax_bottom.set_title(f"(b) {L['diff_series_title']}", loc="left",
                            fontsize=9.5, color=MUTED, pad=8)
    return fig


def figure_to_png_bytes(fig, dpi: int = 160) -> bytes:
    """Serializa una figura matplotlib a PNG con fondo blanco opaco."""
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=dpi, facecolor="white")
    return buffer.getvalue()


def png_to_base64(png: bytes) -> str:
    """PNG -> cadena base64, lista para ``ft.Image(src=...)``."""
    return base64.b64encode(png).decode("ascii")


def render_png(rows: list[dict], dpi: int = 160, **kwargs) -> bytes | None:
    import matplotlib as mpl

    with mpl.rc_context(PLOT_RC):
        fig = build_matplotlib_figure(rows, **kwargs)
        return None if fig is None else figure_to_png_bytes(fig, dpi=dpi)


def render_differential_png(rows: list[dict], dpi: int = 160, **kwargs) -> bytes | None:
    """PNG de la curva diferencial de dos paneles (``None`` sin mediciones)."""
    import matplotlib as mpl

    with mpl.rc_context(PLOT_RC):
        fig = build_differential_figure(rows, **kwargs)
        return None if fig is None else figure_to_png_bytes(fig, dpi=dpi)


# ----------------------------------------------------------------------------
# Plotly (HTML interactivo)
# ----------------------------------------------------------------------------
def build_plotly_figure(
    rows: list[dict],
    title: str | None = None,
    subtitle: str | None = None,
    labels: dict | None = None,
    smooth: bool = True,
    error_bars: bool = False,
    quantity: str = "mag",
):
    """Figura plotly con tema CLARO explícito. ``None`` si no hay datos."""
    import plotly.graph_objects as go

    L = _labels(labels)
    spec = QUANTITIES[quantity]
    data = prepare_data(rows, smooth=smooth, quantity=quantity)
    if not data.n_valid:
        return None
    error_bars = error_bars and quantity == "mag"

    fig = go.Figure()
    if data.n_valid > 1:
        if data.sigma:
            fig.add_hrect(y0=data.center - data.sigma, y1=data.center + data.sigma,
                          fillcolor=REF, opacity=0.08, line_width=0, layer="below")
        fig.add_hline(y=data.center, line=dict(color=REF, width=1.2, dash="dash"))

    ms = _marker_size(data.n_valid) * 1.5
    alpha = _marker_alpha(data.n_valid)
    if quantity == "mag":
        hover = ("<b>%{text}</b><br>MJD %{x:.5f}<br>mag %{y:.4f} ± %{customdata:.4f}"
                 "<extra></extra>") if data.x_is_mjd else (
                "<b>%{text}</b><br>Fotograma %{x:.0f}<br>mag %{y:.4f} ± %{customdata:.4f}"
                "<extra></extra>")
    else:
        hover = ("<b>%{text}</b><br>MJD %{x:.5f}<br>flujo %{y:,.0f} ADU<extra></extra>"
                 if data.x_is_mjd else
                 "<b>%{text}</b><br>Fotograma %{x:.0f}<br>flujo %{y:,.0f} ADU<extra></extra>")

    for key in ("other", "poor", "good"):          # las buenas quedan encima
        items = data.groups[key]
        if not items:
            continue
        color, _, symbol = STYLE[key]
        trace = dict(
            x=[p["x"] for p in items], y=[p["y"] for p in items],
            mode="markers", name=f"{L[key]} ({len(items)})",
            legendrank={"good": 1, "poor": 2, "other": 3}[key],
            text=[p["frame"] for p in items],
            customdata=[p["err"] for p in items],
            opacity=alpha,
            marker=dict(color=color, size=ms, symbol=symbol,
                        line=dict(color="white", width=1 if data.n_valid <= 150 else 0)),
            hovertemplate=hover,
        )
        if error_bars:
            trace["error_y"] = dict(type="data", array=[p["err"] for p in items],
                                    visible=True, color=color, thickness=1, width=2)
        fig.add_trace(go.Scatter(**trace))

    if data.trend:
        fig.add_trace(go.Scatter(
            x=[t[0] for t in data.trend], y=[t[1] for t in data.trend],
            mode="lines", name=L["trend"], hoverinfo="skip", legendrank=4,
            line=dict(color=TREND, width=2, shape="spline", smoothing=0.6),
            opacity=0.75))

    ylo, yhi = _y_limits(data, error_bars)
    decimals = _x_decimals(data)
    head = f"<b>{_title(L, quantity, title)}</b><br><span style='font-size:12px;" \
           f"color:{MUTED}'>{_subtitle(data, L, subtitle).replace(chr(10), '<br>')}</span>"
    axis_common = dict(
        showline=True, linecolor=AXIS, ticks="outside", tickcolor=AXIS,
        gridcolor=GRID, zeroline=False, mirror=False,
        tickfont=dict(color=INK, size=12), title_font=dict(color=INK, size=14),
    )
    fig.update_layout(
        template="plotly_white", paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family="Arial, Helvetica, sans-serif", color=INK),
        title=dict(text=head, x=0.01, xanchor="left", font=dict(size=20, color=INK)),
        height=560, margin=dict(l=80, r=30, t=110, b=70), hovermode="closest",
        legend=dict(orientation="h", x=0, y=-0.18, font=dict(size=12, color=INK)),
        xaxis=dict(title=L["x_mjd" if data.x_is_mjd else "x_index"],
                   tickformat=f".{decimals}f", separatethousands=False,
                   exponentformat="none", **axis_common),
        yaxis=dict(title=L[spec["ylabel"]], range=[ylo, yhi],
                   tickformat=".2f" if quantity == "mag" else ",.0f", **axis_common),
    )
    return fig


def save_plotly_html(fig, path: str, include_plotlyjs=True) -> str:
    """Guarda el HTML. ``include_plotlyjs=True`` lo deja autocontenido (offline)."""
    fig.write_html(
        path, include_plotlyjs=include_plotlyjs, full_html=True,
        config={"displaylogo": False, "responsive": True,
                "toImageButtonOptions": {"format": "png", "scale": 3,
                                          "filename": "curva_de_luz"}},
    )
    return path