import os
import io
import base64
import threading
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from collections import defaultdict

warnings.filterwarnings('ignore')

# Imports astronómicos opcionales — capturan error si no están instalados
try:
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    from astroquery.vizier import Vizier
    ASTRO_AVAILABLE = True
except ImportError:
    ASTRO_AVAILABLE = False


class StarMapService:
    """Servicio que genera el mapa estelar a partir de datos de calibración."""

    FAB_PATH  = "reference/constellationship.fab"
    # Colores para el tema oscuro
    COLORS_CON = ['#00d4aa', '#66ff99', '#4da6ff', '#80dfff', '#99ccff', '#ffcc00', '#ff6699']

    @staticmethod
    def _log(msg):
        """Log interno para debug"""
        print(f"[StarMap] {msg}")

    # ── Catálogo de estrellas ─────────────────────────────────
    @staticmethod
    def cargar_catalogo(ra_c: float, dec_c: float, radio_campo: float = 1.0,
                        mag_limite: float = 8.0):
        """
        Carga el catálogo de estrellas alrededor de las coordenadas dadas.
        
        Args:
            ra_c: Ascensión recta del centro en grados
            dec_c: Declinación del centro en grados
            radio_campo: Radio del campo de observación en grados
            mag_limite: Magnitud límite para las estrellas
        """
        if not ASTRO_AVAILABLE:
            StarMapService._log("Astropy no disponible")
            return None

        try:
            vizier = Vizier(
                columns=['HIP', 'RAICRS', 'DEICRS', 'Vmag'],
                timeout=60
            )
            vizier.ROW_LIMIT = 50000

            # Usar un radio más amplio para mejor cobertura (mínimo 30 grados)
            radio_busqueda = max(30, radio_campo * 60)
            StarMapService._log(f"Buscando estrellas en radio: {radio_busqueda:.1f}°")
            
            coord = SkyCoord(ra=ra_c * u.degree, dec=dec_c * u.degree)
            
            try:
                result = vizier.query_region(
                    coord,
                    radius=radio_busqueda * u.degree,
                    catalog='I/239/hip_main',
                )
                
                if result and len(result) > 0:
                    estrellas = result[0]
                    StarMapService._log(f"Estrellas encontradas (sin filtrar): {len(estrellas)}")
                    
                    # Filtrar por magnitud
                    if 'Vmag' in estrellas.colnames:
                        # Reemplazar valores enmascarados con un valor alto
                        vmag_data = estrellas['Vmag'].filled(99.0)
                        mask = vmag_data <= mag_limite
                        estrellas = estrellas[mask]
                        StarMapService._log(f"Estrellas después de filtro de magnitud: {len(estrellas)}")
                    else:
                        StarMapService._log("No se encontró columna Vmag en el catálogo")
                    
                    return estrellas
                else:
                    StarMapService._log("No se encontraron resultados en VizieR")
                    return None
                    
            except Exception as e:
                StarMapService._log(f"Error en consulta VizieR: {e}")
                return None
                
        except Exception as e:
            StarMapService._log(f"Error cargando catálogo: {e}")
            return None

    # ── Archivo FAB ───────────────────────────────────────────
    @staticmethod
    def cargar_fab() -> list:
        if not os.path.exists(StarMapService.FAB_PATH):
            StarMapService._log(f"Archivo FAB no encontrado: {StarMapService.FAB_PATH}")
            return []

        lineas = []
        try:
            with open(StarMapService.FAB_PATH, 'r',
                      encoding='utf-8', errors='ignore') as f:
                for linea in f:
                    linea = linea.strip()
                    if not linea or linea.startswith('#'):
                        continue
                    partes = linea.split()
                    if len(partes) < 3:
                        continue
                    try:
                        nombre = partes[0]
                        n      = int(partes[1])
                        hips   = [int(partes[i])
                                  for i in range(2,
                                  min(2 + n, len(partes)))]
                        for i in range(0, len(hips) - 1, 2):
                            if i + 1 < len(hips) \
                                    and hips[i] != hips[i + 1]:
                                lineas.append(
                                    (hips[i], hips[i + 1], nombre))
                    except (ValueError, IndexError):
                        continue
            StarMapService._log(f"Cargadas {len(lineas)} líneas de constelaciones")
        except Exception as e:
            StarMapService._log(f"Error cargando FAB: {e}")
        return lineas

    # ── Helpers ───────────────────────────────────────────────
    @staticmethod
    def posiciones_hip(estrellas) -> dict:
        pos = {}
        if estrellas is None:
            return pos
        if 'HIP' not in estrellas.colnames:
            return pos
        for row in estrellas:
            hip_val = row['HIP']
            if not np.ma.is_masked(hip_val) and hip_val is not None:
                try:
                    pos[int(hip_val)] = (
                        float(row['RAICRS']),
                        float(row['DEICRS']),
                    )
                except (ValueError, TypeError):
                    continue
        StarMapService._log(f"Posiciones cargadas: {len(pos)} estrellas")
        return pos

    @staticmethod
    def _centro_constelacion(lineas, pos) -> tuple:
        ras, decs = [], []
        for h1, h2, _ in lineas:
            for h in (h1, h2):
                if h in pos:
                    ras.append(pos[h][0])
                    decs.append(pos[h][1])
        if ras:
            return float(np.mean(ras)), float(np.mean(decs))
        return None, None

    # ── Dibujar con tema oscuro ───────────────────────────────
    @staticmethod
    def dibujar_estrellas(ax, estrellas,
                          ra_min, ra_max, dec_min, dec_max,
                          zoom=False):
        if estrellas is None:
            return
        mask = (
            (estrellas['RAICRS']  >= ra_min)  &
            (estrellas['RAICRS']  <= ra_max)  &
            (estrellas['DEICRS'] >= dec_min) &
            (estrellas['DEICRS'] <= dec_max)
        )
        ef = estrellas[mask]
        if len(ef) == 0:
            return

        if 'Vmag' in ef.colnames:
            mags = ef['Vmag'].filled(6.0)
            # Estrellas más brillantes = más grandes
            sizes = np.clip(80 / (mags + 2) * 15, 8, 60)
            if zoom:
                sizes = sizes * 1.5
        else:
            sizes = 25 if zoom else 15

        # Colores según magnitud (más brillantes = más blancas)
        if 'Vmag' in ef.colnames:
            colors = []
            for mag in mags:
                if mag < 2:
                    colors.append('#ffffff')
                elif mag < 4:
                    colors.append('#ffeedd')
                elif mag < 6:
                    colors.append('#ffddcc')
                else:
                    colors.append('#ffccaa')
        else:
            colors = '#ffddcc'

        ax.scatter(
            ef['RAICRS'], ef['DEICRS'],
            s=sizes, c=colors,
            alpha=0.85,
            marker='o',
            edgecolors='#ffcc88',
            linewidths=0.3,
            zorder=6 if zoom else 3,
        )

    @staticmethod
    def dibujar_constelaciones(ax, lineas, pos,
                               ra_min, ra_max,
                               dec_min, dec_max) -> int:
        if not lineas:
            return 0

        cons = defaultdict(list)
        for h1, h2, n in lineas:
            cons[n].append((h1, h2))

        dibujadas      = 0
        nombres_puestos = set()
        colors          = StarMapService.COLORS_CON

        for i, (nombre, conexiones) in enumerate(cons.items()):
            color        = colors[i % len(colors)]
            lin_actuales = []

            for h1, h2 in conexiones:
                if h1 not in pos or h2 not in pos:
                    continue
                ra1, dec1 = pos[h1]
                ra2, dec2 = pos[h2]
                en_vista = (
                    (ra_min <= ra1 <= ra_max and
                     dec_min <= dec1 <= dec_max) or
                    (ra_min <= ra2 <= ra_max and
                     dec_min <= dec2 <= dec_max)
                )
                if not en_vista:
                    continue
                ax.plot([ra1, ra2], [dec1, dec2],
                        color=color, alpha=0.7,
                        linewidth=1.5,
                        solid_capstyle='round', zorder=4)
                dibujadas  += 1
                lin_actuales.append((h1, h2, nombre))

            if not lin_actuales:
                continue

            ra_c, dec_c = StarMapService._centro_constelacion(
                lin_actuales, pos)
            if ra_c is None:
                continue
            if not (ra_min <= ra_c <= ra_max and
                    dec_min <= dec_c <= dec_max):
                continue

            radio_v = (ra_max - ra_min) / 10
            solapado = any(
                abs(ra_c - rp) < radio_v and
                abs(dec_c - dp) < radio_v
                for rp, dp in nombres_puestos
            )
            if not solapado:
                ax.text(ra_c, dec_c, nombre,
                        color=color, fontsize=10,
                        ha='center', va='center',
                        alpha=0.9, zorder=5,
                        fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2',
                                 facecolor='#0a0a1a',
                                 alpha=0.7,
                                 edgecolor=color,
                                 linewidth=0.5))
                nombres_puestos.add((ra_c, dec_c))

        return dibujadas

    @staticmethod
    def _config_subplot(ax, ra_min, ra_max,
                        dec_min, dec_max, titulo: str):
        # Fondo oscuro
        ax.set_facecolor('#0a0a1a')
        ax.set_xlim(ra_max, ra_min)
        ax.set_ylim(dec_min, dec_max)

        # Grid y líneas
        rango_ra = ra_max - ra_min
        i_ra = (60 if rango_ra > 180 else
                30 if rango_ra > 120 else
                15 if rango_ra > 60  else
                5  if rango_ra > 20  else 2)

        for ra in np.arange(
                int(ra_min / i_ra) * i_ra,
                ra_max + i_ra, i_ra):
            if ra_min <= ra <= ra_max:
                ax.axvline(x=ra, color='#1a3d4d',
                           alpha=0.5, linewidth=0.8)
                if i_ra >= 5:
                    ax.text(ra,
                            dec_max - (dec_max - dec_min) * 0.02,
                            f'{ra:.0f}°',
                            ha='center', va='top',
                            color='#66b3ff', fontsize=9,
                            fontweight='bold', alpha=0.7)

        rango_dec = dec_max - dec_min
        i_dec = (60 if rango_dec > 180 else
                 30 if rango_dec > 120 else
                 15 if rango_dec > 60  else
                 5  if rango_dec > 20  else 2)

        for dec in np.arange(
                int(dec_min / i_dec) * i_dec,
                dec_max + i_dec, i_dec):
            if dec_min <= dec <= dec_max:
                ax.axhline(y=dec, color='#1a3d4d',
                           alpha=0.5, linewidth=0.8)
                if i_dec >= 5:
                    ax.text(
                        ra_max - (ra_max - ra_min) * 0.01,
                        dec, f'{dec:.0f}°',
                        ha='right', va='center',
                        color='#66ff99', fontsize=9,
                        fontweight='bold', alpha=0.7)

        ax.grid(True, color='#1a3d4d', alpha=0.3,
                linewidth=0.5, linestyle='-')
        ax.set_xlabel('Ascensión Recta (°)',
                      color='#66b3ff', fontsize=11,
                      fontweight='bold')
        ax.set_ylabel('Declinación (°)',
                      color='#66ff99', fontsize=11,
                      fontweight='bold')
        ax.tick_params(colors='#888888', labelsize=9)
        ax.set_title(titulo, color='#ffffff',
                     fontsize=13, pad=12,
                     fontweight='bold')

    # ── Generar ───────────────────────────────────────────────
    @staticmethod
    def generar(ra_c: float, dec_c: float,
                radio: float) -> tuple[str | None, str]:
        """
        Genera el mapa estelar.
        Retorna (base64_png, mensaje).
        """
        if not ASTRO_AVAILABLE:
            return None, (
                "Instala astropy y astroquery:\n"
                "pip install astropy astroquery"
            )

        try:
            # Configurar estilo oscuro
            plt.style.use('dark_background')
            plt.rcParams.update({
                'figure.facecolor': '#0a0a1a',
                'axes.facecolor': '#0a0a1a',
                'font.size': 11,
                'text.color': '#ffffff',
            })

            StarMapService._log(f"Generando mapa para RA={ra_c}, Dec={dec_c}, Radio={radio}")
            
            # Pasar el radio del campo a la función de catálogo
            estrellas = StarMapService.cargar_catalogo(ra_c, dec_c, radio)
            lineas    = StarMapService.cargar_fab()
            pos       = StarMapService.posiciones_hip(estrellas)

            if estrellas is None or len(estrellas) == 0:
                return None, "No se encontraron estrellas en el catálogo"

            fig, (ax1, ax2) = plt.subplots(
                1, 2, figsize=(24, 12),
                facecolor='#0a0a1a', dpi=120)
            
            fig.suptitle(
                'Mapa Estelar — Coordenadas Ecuatoriales',
                color='#ffffff', fontsize=18,
                fontweight='bold', y=0.96)

            # ── Vista panorámica ──────────────────────────────
            rv = max(30, radio * 60)
            StarMapService._config_subplot(
                ax1,
                ra_c - rv, ra_c + rv,
                dec_c - rv, dec_c + rv,
                '🌌 Vista Panorámica',
            )
            StarMapService.dibujar_estrellas(
                ax1, estrellas,
                ra_c - rv, ra_c + rv,
                dec_c - rv, dec_c + rv,
            )
            StarMapService.dibujar_constelaciones(
                ax1, lineas, pos,
                ra_c - rv, ra_c + rv,
                dec_c - rv, dec_c + rv,
            )
            
            # Marcar centro
            ax1.plot(ra_c, dec_c, 'o',
                     markersize=10,
                     markerfacecolor='#ff6b6b',
                     markeredgecolor='#ff9999',
                     linewidth=2, alpha=0.9, zorder=7)
            
            # Círculo de área de interés
            circ = plt.Circle(
                (ra_c, dec_c), rv / 4,
                fill=False, color='#ff6b6b',
                linewidth=1.5, alpha=0.6,
                linestyle='--', zorder=6)
            ax1.add_patch(circ)

            # ── Vista zoom ────────────────────────────────────
            rz = max(5, radio * 5)
            StarMapService._config_subplot(
                ax2,
                ra_c - rz, ra_c + rz,
                dec_c - rz, dec_c + rz,
                '🔭 Campo de Observación',
            )
            StarMapService.dibujar_estrellas(
                ax2, estrellas,
                ra_c - rz, ra_c + rz,
                dec_c - rz, dec_c + rz,
                zoom=True,
            )
            StarMapService.dibujar_constelaciones(
                ax2, lineas, pos,
                ra_c - rz, ra_c + rz,
                dec_c - rz, dec_c + rz,
            )

            # Campo de observación con efecto glow
            for alpha, lw, ls, fc_alpha in [
                (0.9, 3, '-',  0.0),
                (0.2, 0, '-',  0.1),
                (0.6, 1.5, '--', 0.0),
            ]:
                c = plt.Circle(
                    (ra_c, dec_c), radio,
                    fill=(fc_alpha > 0),
                    facecolor='#ff3333' if fc_alpha > 0
                    else 'none',
                    edgecolor='#ff4444',
                    alpha=alpha, linewidth=lw,
                    linestyle=ls, zorder=8)
                ax2.add_patch(c)

            # Centro con cruz de coordenadas
            ax2.plot(ra_c, dec_c, 'o',
                     markersize=16,
                     markerfacecolor='#ff3333',
                     markeredgecolor='#ffffff',
                     linewidth=2, alpha=1.0, zorder=10)

            cs = radio * 0.2
            ax2.plot([ra_c - cs, ra_c + cs],
                     [dec_c, dec_c],
                     color='#ff6666', linewidth=2,
                     alpha=0.8, zorder=9)
            ax2.plot([ra_c, ra_c],
                     [dec_c - cs, dec_c + cs],
                     color='#ff6666', linewidth=2,
                     alpha=0.8, zorder=9)

            # Etiqueta del campo
            ax2.text(ra_c,
                     dec_c - radio * 1.2,
                     '📍 CAMPO DE OBSERVACIÓN',
                     ha='center', va='center',
                     color='#ff8888', fontsize=10,
                     fontweight='bold', alpha=0.9,
                     zorder=10,
                     bbox=dict(boxstyle='round,pad=0.3',
                               facecolor='#0a0a1a',
                               alpha=0.8,
                               edgecolor='#ff6666',
                               linewidth=1))

            # Leyenda con estilo oscuro
            ley = [
                plt.Line2D([0], [0], color='#ff4444',
                           linewidth=3,
                           label='🔭 Campo de Observación'),
                plt.Line2D([0], [0], color='#00d4aa',
                           linewidth=2,
                           label='✨ Constelaciones'),
                plt.Line2D([0], [0], marker='o', color='w',
                           markerfacecolor='#ffddcc',
                           markersize=8, linewidth=0,
                           label='⭐ Estrellas'),
            ]
            ax2.legend(handles=ley,
                       loc='upper left',
                       fontsize=9,
                       facecolor='#0a0a1a',
                       edgecolor='#333333',
                       labelcolor='#cccccc',
                       framealpha=0.9)

            plt.tight_layout()
            plt.subplots_adjust(top=0.92)

            buf = io.BytesIO()
            fig.savefig(buf, format='png', dpi=130,
                        bbox_inches='tight',
                        facecolor='#0a0a1a',
                        edgecolor='none',
                        pad_inches=0.1)
            plt.close(fig)
            buf.seek(0)

            b64 = base64.b64encode(
                buf.read()).decode('utf-8')
            n_estrellas = len(estrellas) if estrellas else 0
            n_constelaciones = len(set([c for _, _, c in lineas])) if lineas else 0
            
            return b64, (
                f"Mapa generado • {n_estrellas} estrellas • {n_constelaciones} constelaciones"
            )

        except Exception as e:
            plt.close('all')
            import traceback
            traceback.print_exc()
            return None, f"Error: {str(e)}"

    # ── API pública asíncrona ─────────────────────────────────
    @staticmethod
    def generar_async(ra_c: float, dec_c: float,
                      radio: float,
                      on_done) -> threading.Thread:
        """
        Lanza generación en hilo separado.
        on_done(b64: str|None, msg: str)
        """
        def _run():
            b64, msg = StarMapService.generar(ra_c, dec_c, radio)
            on_done(b64, msg)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return t