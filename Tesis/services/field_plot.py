# services/field_plot.py
"""Gráficas del campo de estrellas compartidas entre vistas.

* ``render_field_b64``: imagen FITS del campo con un círculo por
  estrella (usada en la selección de estrellas).
* ``render_field_graph_b64``: grafo de nodos del catálogo — estrellas
  como nodos unidos a sus K vecinas más cercanas (usada en la
  validación del campo).
"""

from __future__ import annotations

import base64
import io

import matplotlib

matplotlib.use("Agg")

import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from astropy.visualization import ZScaleInterval, ImageNormalize, AsinhStretch
from matplotlib.patches import Circle

from core.i18n import I18n


def render_field_b64(img_data, df, refs, estudio) -> str | None:
    """Devuelve la gráfica del campo como PNG en base64.

    Args:
        img_data: array 2D de la imagen FITS.
        df: catálogo con columnas ``id``, ``x_pixel``, ``y_pixel`` y
            opcionalmente ``mag_catalogo``.
        refs: ids de las estrellas de referencia.
        estudio: id de la estrella de estudio (o None).
    """
    if img_data is None or df is None:
        return None

    try:
        plt.style.use("dark_background")

        fig, ax = plt.subplots(figsize=(14, 9.5), facecolor="#070b14")

        ax.set_facecolor("#070b14")

        # Normalización
        norm = ImageNormalize(
            img_data, interval=ZScaleInterval(), stretch=AsinhStretch(a=0.08)
        )

        ax.imshow(
            img_data,
            cmap="inferno",
            norm=norm,
            origin="lower",
            interpolation="nearest",
            alpha=1.0,
        )

        # Grid sutil
        ax.grid(color="white", alpha=0.05, linestyle="--", linewidth=0.4)

        # Estrellas (nodos)
        for _, row in df.iterrows():
            eid = row["id"]

            xp = float(row["x_pixel"])
            yp = float(row["y_pixel"])

            mag_cat = row.get("mag_catalogo", np.nan)

            is_ref = eid in refs
            is_est = eid == estudio

            if is_ref:
                edge_color = "#2da8ff"
                text_color = "#5cc0ff"

                radius = 34
                lw = 2.8

                label = (
                    f"{eid}\nMAG {float(mag_cat):.2f}"
                    if pd.notna(mag_cat)
                    else f"{eid}"
                )

                z = 10

            elif is_est:
                edge_color = "#ff4d4d"
                text_color = "#ff8080"

                radius = 34
                lw = 3.0

                label = f"{eid}"

                z = 11

            else:
                edge_color = "#b0bec5"
                text_color = "#eceff1"

                radius = 20
                lw = 1.2

                label = f"{eid}"

                z = 5

            # Círculo principal
            circ = Circle(
                (xp, yp),
                radius=radius,
                fill=False,
                edgecolor=edge_color,
                linewidth=lw,
                alpha=0.95,
                zorder=z,
            )

            ax.add_patch(circ)

            # Glow exterior
            glow = Circle(
                (xp, yp),
                radius=radius + 1.5,
                fill=False,
                edgecolor=edge_color,
                linewidth=6,
                alpha=0.10,
                zorder=z - 1,
            )

            ax.add_patch(glow)

            # Etiqueta
            txt = ax.text(
                xp + radius + 8,
                yp,
                label,
                fontsize=11 if (is_ref or is_est) else 9,
                color=text_color,
                va="center",
                ha="left",
                fontweight="bold",
                zorder=z + 2,
                bbox=dict(
                    boxstyle="round,pad=0.25",
                    facecolor="black",
                    edgecolor="none",
                    alpha=0.55,
                ),
            )

            txt.set_path_effects(
                [pe.withStroke(linewidth=3.2, foreground="black")]
            )

        # Leyenda
        from matplotlib.lines import Line2D

        handles = [
            Line2D(
                [0],
                [0],
                color="#2da8ff",
                lw=3,
                label=I18n.t("seleccion_estrellas.plot_referencia").format(
                    count=len(refs)
                ),
            ),
            Line2D(
                [0],
                [0],
                color="#ff4d4d",
                lw=3,
                label=I18n.t("seleccion_estrellas.plot_estudio").format(
                    count=1 if estudio is not None else 0
                ),
            ),
            Line2D(
                [0],
                [0],
                color="#b0bec5",
                lw=1.5,
                label=I18n.t("seleccion_estrellas.plot_no_seleccionado"),
            ),
        ]

        leg = ax.legend(
            handles=handles,
            loc="upper right",
            fontsize=10,
            framealpha=0.85,
            facecolor="#101722",
            edgecolor="#263238",
        )

        for t in leg.get_texts():
            t.set_color("white")

        ax.set_title(
            I18n.t("seleccion_estrellas.plot_titulo"),
            fontsize=18,
            color="#e3f2fd",
            pad=18,
            fontweight="bold",
        )

        ax.set_xlabel(
            I18n.t("seleccion_estrellas.eje_x"), fontsize=11, color="#90a4ae"
        )

        ax.set_ylabel(
            I18n.t("seleccion_estrellas.eje_y"), fontsize=11, color="#90a4ae"
        )

        ax.tick_params(colors="#78909c", labelsize=9)

        for spine in ax.spines.values():
            spine.set_color("#37474f")
            spine.set_linewidth(1.2)

        fig.tight_layout()

        buf = io.BytesIO()

        fig.savefig(
            buf, format="png", dpi=100, bbox_inches="tight", facecolor="#070b14"
        )

        plt.close(fig)

        buf.seek(0)

        return base64.b64encode(buf.read()).decode("utf-8")

    except Exception as e:
        print(f"[FieldPlot] Error generando gráfica: {e}")
        plt.close("all")
        return None


def render_field_graph_b64(df, refs, estudio, k: int = 3) -> str | None:
    """Grafo de nodos del catálogo (sin imagen de fondo).

    Cada estrella es un nodo en sus coordenadas de píxel y se une con
    una arista a sus ``k`` vecinas más cercanas. Colores: azul =
    referencias, rojo = estrella de estudio, gris = resto.

    Args:
        df: catálogo con columnas ``id``, ``x_pixel``, ``y_pixel`` y
            opcionalmente ``mag_catalogo``.
        refs: ids de las estrellas de referencia.
        estudio: id de la estrella de estudio (o None).
        k: número de vecinos por nodo (aristas del grafo).
    """
    if df is None or len(df) == 0:
        return None
    if not {"id", "x_pixel", "y_pixel"}.issubset(df.columns):
        return None

    data = df.dropna(subset=["x_pixel", "y_pixel"]).reset_index(drop=True)
    if len(data) == 0:
        return None

    try:
        xy = data[["x_pixel", "y_pixel"]].to_numpy(dtype=float)
        ids = data["id"].tolist()
        mags = (
            data["mag_catalogo"].to_numpy(dtype=float)
            if "mag_catalogo" in data.columns
            else np.full(len(data), np.nan)
        )
        n = len(xy)

        # Aristas: k vecinas más cercanas (sin auto-aristas)
        k_eff = max(1, min(int(k), n - 1))
        if n > 1:
            d2 = ((xy[:, None, :] - xy[None, :, :]) ** 2).sum(axis=-1)
            np.fill_diagonal(d2, np.inf)
            vecinos = np.argsort(d2, axis=1)[:, :k_eff]
            aristas = set()
            for i in range(n):
                for j in vecinos[i]:
                    a, b = (i, int(j)) if i < j else (int(j), i)
                    if a != b:
                        aristas.add((a, b))
        else:
            aristas = set()

        plt.style.use("dark_background")

        fig, ax = plt.subplots(figsize=(14, 9.5), facecolor="#0b1220")
        ax.set_facecolor("#0f1a26")

        # Aristas en dos pasadas: halo tenue + línea clara. Sobre fondo
        # oscuro una sola línea fina se pierde; el halo la separa del
        # fondo y la línea principal la hace legible.
        for a, b in aristas:
            ax.plot(
                [xy[a, 0], xy[b, 0]],
                [xy[a, 1], xy[b, 1]],
                color="#4fc3f7",
                linewidth=3.4,
                alpha=0.10,
                zorder=0,
                solid_capstyle="round",
            )
        for a, b in aristas:
            ax.plot(
                [xy[a, 0], xy[b, 0]],
                [xy[a, 1], xy[b, 1]],
                color="#cfd8dc",
                linewidth=1.15,
                alpha=0.65,
                zorder=1,
                solid_capstyle="round",
            )

        # Nodos por rol
        refs = set(refs or [])
        es_ref = [i for i, sid in enumerate(ids) if sid in refs]
        es_est = [i for i, sid in enumerate(ids) if sid == estudio]
        es_otro = [
            i for i, sid in enumerate(ids)
            if sid not in refs and sid != estudio
        ]

        if es_otro:
            ax.scatter(
                xy[es_otro, 0], xy[es_otro, 1],
                s=90, c="#b0bec5", edgecolors="#eceff1",
                linewidths=1.0, alpha=0.9, zorder=5,
            )
        if es_ref:
            ax.scatter(
                xy[es_ref, 0], xy[es_ref, 1],
                s=220, c="#2da8ff", edgecolors="#e3f2fd",
                linewidths=1.6, alpha=0.95, zorder=10,
            )
        if es_est:
            ax.scatter(
                xy[es_est, 0], xy[es_est, 1],
                s=260, c="#ff4d4d", edgecolors="#ffe0e0",
                linewidths=1.8, alpha=1.0, zorder=11,
            )

        # Etiquetas
        for i, sid in enumerate(ids):
            if i in es_ref or i in es_est:
                etiqueta = (
                    f"{sid}\nMAG {mags[i]:.2f}"
                    if np.isfinite(mags[i])
                    else f"{sid}"
                )
                color = "#5cc0ff" if i in es_ref else "#ff8080"
                fontsize = 11
            else:
                etiqueta = f"{sid}"
                color = "#eceff1"
                fontsize = 8
            txt = ax.text(
                xy[i, 0] + 8,
                xy[i, 1],
                etiqueta,
                fontsize=fontsize,
                color=color,
                va="center",
                ha="left",
                fontweight="bold",
                zorder=20,
                bbox=dict(
                    boxstyle="round,pad=0.25",
                    facecolor="black",
                    edgecolor="none",
                    alpha=0.55,
                ),
            )
            txt.set_path_effects(
                [pe.withStroke(linewidth=3.0, foreground="black")]
            )

        # Leyenda
        from matplotlib.lines import Line2D

        handles = [
            Line2D(
                [0], [0], marker="o", linestyle="",
                markerfacecolor="#2da8ff", markeredgecolor="#e3f2fd",
                markersize=10,
                label=I18n.t(
                    "validacion_estrellas.graph_references"
                ).format(count=len(es_ref)),
            ),
            Line2D(
                [0], [0], marker="o", linestyle="",
                markerfacecolor="#ff4d4d", markeredgecolor="#ffe0e0",
                markersize=11,
                label=I18n.t(
                    "validacion_estrellas.graph_study"
                ).format(count=len(es_est)),
            ),
            Line2D(
                [0], [0], marker="o", linestyle="",
                markerfacecolor="#b0bec5", markeredgecolor="#eceff1",
                markersize=8,
                label=I18n.t(
                    "validacion_estrellas.graph_other"
                ).format(count=len(es_otro)),
            ),
            Line2D(
                [0], [0], color="#cfd8dc", lw=1.5,
                label=I18n.t(
                    "validacion_estrellas.graph_neighbors"
                ).format(count=k_eff),
            ),
        ]

        leg = ax.legend(
            handles=handles,
            loc="upper right",
            fontsize=10,
            framealpha=0.85,
            facecolor="#101722",
            edgecolor="#263238",
        )
        for t in leg.get_texts():
            t.set_color("white")

        ax.set_title(
            I18n.t("validacion_estrellas.graph_title").format(count=k_eff),
            fontsize=18,
            color="#e3f2fd",
            pad=18,
            fontweight="bold",
        )
        ax.set_xlabel(
            I18n.t("validacion_estrellas.axis_x"),
            fontsize=11, color="#90a4ae",
        )
        ax.set_ylabel(
            I18n.t("validacion_estrellas.axis_y"),
            fontsize=11, color="#90a4ae",
        )
        ax.tick_params(colors="#78909c", labelsize=9)
        ax.grid(color="white", alpha=0.06, linestyle="--", linewidth=0.4)

        # Orientación consistente con la imagen del paso de selección
        ax.set_aspect("equal", adjustable="datalim")

        for spine in ax.spines.values():
            spine.set_color("#37474f")
            spine.set_linewidth(1.2)

        fig.tight_layout()

        buf = io.BytesIO()
        fig.savefig(
            buf, format="png", dpi=100, bbox_inches="tight",
            facecolor="#0b1220",
        )
        plt.close(fig)
        buf.seek(0)
        return base64.b64encode(buf.read()).decode("utf-8")

    except Exception as e:
        print(f"[FieldPlot] Error generando grafo: {e}")
        plt.close("all")
        return None
