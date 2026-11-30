import csv
import io
import base64
import threading
import warnings
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from collections import defaultdict

warnings.filterwarnings('ignore')

# Imports astronómicos
try:
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    from astropy.table import Table
    ASTROPY_AVAILABLE = True
except ImportError:
    ASTROPY_AVAILABLE = False

try:
    from astroquery.vizier import Vizier
    VIZIER_AVAILABLE = True
except ImportError:
    VIZIER_AVAILABLE = False

ASTRO_AVAILABLE = ASTROPY_AVAILABLE and VIZIER_AVAILABLE


class StarMapService:
    """Servicio que genera el mapa estelar a partir de datos de calibración."""

    FAB_PATH = Path(__file__).resolve().parents[1] / "reference" / "constellationship.fab"
    HIP_CATALOG_PATH = Path(__file__).resolve().parents[1] / "reference" / "hip_constellation.csv"
    # Colores para constelaciones
    COLORS_CON = ['#00d4aa', '#66ff99', '#4da6ff', '#80dfff', '#99ccff', '#ffcc00', '#ff6699']

    @staticmethod
    def _log(msg):
        print(f"[StarMap] {msg}")

    @staticmethod
    def cargar_catalogo_local():
        """Carga el subconjunto Hipparcos incluido con las conexiones de constelaciones."""
        if not ASTROPY_AVAILABLE:
            return None, {}, "Astropy no está disponible para leer el catálogo HIP local."
        if not StarMapService.HIP_CATALOG_PATH.is_file():
            return None, {}, (
                f"No se encontró el catálogo HIP local: "
                f"{StarMapService.HIP_CATALOG_PATH}"
            )

        try:
            with StarMapService.HIP_CATALOG_PATH.open(
                "r", encoding="utf-8", newline=""
            ) as source:
                rows = [
                    row for row in csv.DictReader(
                        line for line in source if not line.startswith("#")
                    )
                ]
            stars = Table(
                rows=[
                    (
                        int(row["HIP"]),
                        float(row["RAICRS"]),
                        float(row["DEICRS"]),
                        float(row["Vmag"]) if row["Vmag"].strip() else np.nan,
                    )
                    for row in rows
                ],
                names=("HIP", "RAICRS", "DEICRS", "Vmag"),
                dtype=(int, float, float, float),
            )
            StarMapService._log(
                f"Catálogo HIP local cargado: {len(stars)} estrellas"
            )
            return stars, StarMapService._nombres_estrellas_locales(), ""
        except (OSError, KeyError, TypeError, ValueError) as exc:
            return None, {}, f"No se pudo leer el catálogo HIP local: {exc}"

    @staticmethod
    def _nombres_estrellas_locales():
        return {
            32349: "Sirius", 33856: "Canopus", 30438: "Arcturus", 71683: "Vega",
            91262: "Capella", 24436: "Rigel", 27989: "Betelgeuse", 60718: "Spica",
            49641: "Regulus", 113368: "Fomalhaut", 102098: "Antares", 21421: "Pollux",
            15863: "Procyon", 102488: "Altair", 27366: "Polaris", 85927: "Mizar",
            65378: "Dubhe", 54061: "Merak", 50583: "Megrez", 62956: "Alioth",
            67275: "Kochab", 72607: "Alpheratz", 109268: "Deneb", 107315: "Sabik",
            37279: "Aldebaran", 24608: "Bellatrix", 25336: "Elnath", 26727: "Saiph",
            34444: "Wezen", 35904: "Naos", 44816: "Mimosa", 45238: "Gacrux",
            46390: "Acrux", 61084: "Hadar", 68702: "Shaula", 74824: "Sargas",
            78401: "Kaus Australis", 82396: "Nunki", 84012: "Ascella", 88635: "Kaus Media",
            89931: "Kaus Borealis", 92855: "Peacock", 113881: "Enif", 11767: "Mira",
        }

    # ── Catálogo de estrellas con nombres ─────────────────────────
    @staticmethod
    def cargar_catalogo(ra_c: float, dec_c: float, radio_campo: float = 1.0, mag_limite: float = 8.0):
        """Carga el catálogo de estrellas alrededor de las coordenadas dadas."""
        if not ASTRO_AVAILABLE:
            StarMapService._log("Astropy no disponible")
            return None, {}, "Astropy no está disponible."

        try:
            vizier = Vizier(columns=['HIP', 'RAICRS', 'DEICRS', 'Vmag'], timeout=20)
            vizier.ROW_LIMIT = 50000

            # El catálogo debe cubrir al menos el campo panorámico mostrado.
            radio_busqueda = max(35, radio_campo * 70)
            StarMapService._log(f"Buscando estrellas en radio: {radio_busqueda:.1f}°")

            coord = SkyCoord(ra=ra_c * u.degree, dec=dec_c * u.degree)

            try:
                result = vizier.query_region(coord, radius=radio_busqueda * u.degree, catalog='I/239/hip_main')

                if result and len(result) > 0:
                    estrellas = result[0]
                    StarMapService._log(f"Estrellas encontradas (sin filtrar): {len(estrellas)}")

                    # Filtrar por magnitud
                    if 'Vmag' in estrellas.colnames:
                        vmag_data = estrellas['Vmag'].filled(99.0)
                        mask = vmag_data <= mag_limite
                        estrellas = estrellas[mask]
                        StarMapService._log(f"Estrellas después de filtro de magnitud: {len(estrellas)}")

                    return (
                        estrellas,
                        StarMapService._nombres_estrellas_locales(),
                        "",
                    )
                else:
                    StarMapService._log("No se encontraron resultados en VizieR")
                    return None, {}, "VizieR no encontró estrellas para el área solicitada."

            except Exception as e:
                StarMapService._log(f"Error en consulta VizieR: {e}")
                return None, {}, f"Falló la consulta a VizieR: {e}"

        except Exception as e:
            StarMapService._log(f"Error cargando catálogo: {e}")
            return None, {}, f"No se pudo cargar el catálogo HIP: {e}"

    @staticmethod
    def _cargar_nombres_estrellas(coord, radio_busqueda):
        """Carga nombres de forma opcional, sin bloquear el mapa con reintentos."""
        nombres = StarMapService._nombres_estrellas_locales()

        if not VIZIER_AVAILABLE:
            return nombres, "astroquery no está disponible."
        try:
            vizier = Vizier(columns=["HIP", "Name"], timeout=5)
            vizier.ROW_LIMIT = 5000
            resultado = vizier.query_region(
                coord,
                radius=radio_busqueda * u.degree,
                catalog="I/311/hip2",
            )
            if resultado and len(resultado) > 0:
                for row in resultado[0]:
                    if "HIP" not in row.colnames or "Name" not in row.colnames:
                        continue
                    try:
                        hip = int(row["HIP"])
                        name_value = row["Name"]
                        if np.ma.is_masked(name_value):
                            continue
                        name = str(name_value).strip()
                        if (name and not name.isdigit() and len(name) > 1
                                and not name.startswith(("HD", "BD", "CD", "CPD", "TYC"))):
                            nombres[hip] = name
                    except (ValueError, TypeError):
                        continue
        except Exception as exc:
            StarMapService._log(f"Catálogo de nombres no disponible: {exc}")
            return nombres, f"No se pudieron consultar nombres adicionales en VizieR: {exc}"

        StarMapService._log(
            f"Nombres disponibles (incluidos los incorporados): {len(nombres)}")
        return nombres, ""

    # ── Archivo FAB (constelaciones) ─────────────────────────────
    @staticmethod
    def cargar_fab() -> list:
        """Carga el archivo de líneas de constelaciones."""
        if not StarMapService.FAB_PATH.exists():
            StarMapService._log(f"Archivo FAB no encontrado: {StarMapService.FAB_PATH}")
            return []

        lineas = []
        try:
            with StarMapService.FAB_PATH.open(
                'r', encoding='utf-8', errors='ignore'
            ) as f:
                for linea in f:
                    linea = linea.strip()
                    if not linea or linea.startswith('#'):
                        continue
                    partes = linea.split()
                    if len(partes) < 3:
                        continue
                    try:
                        nombre = partes[0]
                        int(partes[1])
                        hip_tokens = partes[2:]
                        if len(hip_tokens) % 2:
                            StarMapService._log(
                                f"Registro FAB incompleto para {nombre}; "
                                "se descarta el último HIP sin pareja."
                            )
                            hip_tokens = hip_tokens[:-1]
                        hips = [int(hip) for hip in hip_tokens]
                        for i in range(0, len(hips), 2):
                            if hips[i] != hips[i + 1]:
                                lineas.append((hips[i], hips[i + 1], nombre))
                    except (ValueError, IndexError):
                        continue
            StarMapService._log(f"Cargadas {len(lineas)} líneas de constelaciones")
        except Exception as e:
            StarMapService._log(f"Error cargando FAB: {e}")
        return lineas

    # ── Posiciones HIP ──────────────────────────────────────────
    @staticmethod
    def posiciones_hip(estrellas) -> dict:
        """Extrae posiciones RA/Dec de las estrellas por HIP."""
        pos = {}
        if estrellas is None:
            return pos
        for row in estrellas:
            hip_val = row['HIP']
            if not np.ma.is_masked(hip_val) and hip_val is not None:
                try:
                    pos[int(hip_val)] = (float(row['RAICRS']), float(row['DEICRS']))
                except (ValueError, TypeError):
                    continue
        StarMapService._log(f"Posiciones cargadas: {len(pos)} estrellas")
        return pos

    @staticmethod
    def _normalizar_ra(ra, centro_ra: float):
        """Lleva RA al intervalo de 180° alrededor del centro del mapa."""
        return (
            (np.asarray(ra, dtype=float) - centro_ra + 180.0) % 360.0
            - 180.0 + centro_ra
        )

    # ── Dibujar estrellas (con distinción para estrellas nombradas) ──
    # ── Dibujar estrellas (con distinción para estrellas nombradas) ──
    @staticmethod
    def dibujar_estrellas(ax, estrellas, nombres, ra_min, ra_max, dec_min, dec_max, zoom=False):
        """Dibuja las estrellas. Las que tienen nombre se destacan con color dorado."""
        if estrellas is None or len(estrellas) == 0:
            return
        
        # Convertir a arrays numpy para filtrar
        ras = StarMapService._normalizar_ra(
            [float(row['RAICRS']) for row in estrellas],
            (ra_min + ra_max) / 2,
        )
        decs = np.array([float(row['DEICRS']) for row in estrellas])
        mags = np.array([row['Vmag'] if 'Vmag' in row.colnames and not np.ma.is_masked(row['Vmag']) else 6.0 for row in estrellas])
        
        # Filtrar por región
        mask = (ras >= ra_min) & (ras <= ra_max) & (decs >= dec_min) & (decs <= dec_max)
        
        if not np.any(mask):
            return
        
        ras_filt = ras[mask]
        decs_filt = decs[mask]
        mags_filt = mags[mask]
        
        # Obtener HIPs para identificar estrellas con nombre
        hips = []
        for i, row in enumerate(estrellas):
            if mask[i]:
                try:
                    hip = int(row['HIP']) if not np.ma.is_masked(row['HIP']) else None
                    hips.append(hip)
                except (ValueError, TypeError):
                    hips.append(None)
        
        # Separar estrellas con nombre y sin nombre - convertir a arrays numpy
        mask_nombre = np.array([hip is not None and hip in nombres and nombres[hip] != str(hip) for hip in hips])
        
        # Tamaños basados en magnitud
        sizes = np.clip(20 / (mags_filt + 3) * 6, 2, 12)
        if zoom:
            sizes = sizes * 1.2
        
        # Dibujar estrellas sin nombre (blancas)
        mask_sin_nombre = ~mask_nombre
        if np.any(mask_sin_nombre):
            ax.scatter(ras_filt[mask_sin_nombre], decs_filt[mask_sin_nombre],
                    s=sizes[mask_sin_nombre], c='#ffffff', alpha=0.85,
                    marker='o', edgecolors='#ffcc88', linewidths=0.2,
                    zorder=6 if zoom else 3)
        
        # Dibujar estrellas con nombre (doradas, más grandes)
        if np.any(mask_nombre):
            ax.scatter(ras_filt[mask_nombre], decs_filt[mask_nombre],
                    s=sizes[mask_nombre] * 1.3, c='#ffaa33', alpha=0.95,
                    marker='o', edgecolors='#ffdd77', linewidths=0.4,
                    zorder=7)

    @staticmethod
    def dibujar_coordenadas_locales(ax, coordenadas, centro_ra, ra_min, ra_max, dec_min, dec_max):
        """Superpone estrellas medidas en CORR, diferenciadas del catálogo HIP."""
        if not coordenadas:
            return 0
        coords = np.asarray(coordenadas, dtype=float)
        if coords.ndim != 2 or coords.shape[1] != 2:
            raise ValueError("Las coordenadas CORR deben ser pares RA/Dec.")
        ras = StarMapService._normalizar_ra(coords[:, 0], centro_ra)
        decs = coords[:, 1]
        visibles = (
            np.isfinite(ras)
            & np.isfinite(decs)
            & (ras >= ra_min)
            & (ras <= ra_max)
            & (decs >= dec_min)
            & (decs <= dec_max)
        )
        if np.any(visibles):
            ax.scatter(
                ras[visibles],
                decs[visibles],
                s=24,
                marker="x",
                color="#ff70d0",
                linewidths=0.9,
                alpha=0.9,
                zorder=8,
            )
        return int(np.count_nonzero(visibles))

    # ── Dibujar constelaciones ───────────────────────────────────
    @staticmethod
    def dibujar_constelaciones(ax, lineas, pos, ra_min, ra_max, dec_min, dec_max) -> int:
        """Dibuja las líneas de constelaciones con mayor grosor y visibilidad."""
        if not lineas:
            return 0

        cons = defaultdict(list)
        for h1, h2, n in lineas:
            cons[n].append((h1, h2))

        dibujadas = 0
        nombres_puestos = set()
        colors = StarMapService.COLORS_CON
        centro_ra = (ra_min + ra_max) / 2

        for i, (nombre, conexiones) in enumerate(cons.items()):
            color = colors[i % len(colors)]
            lin_actuales = []

            for h1, h2 in conexiones:
                if h1 not in pos or h2 not in pos:
                    continue
                ra1, dec1 = pos[h1]
                ra2, dec2 = pos[h2]
                ra1 = float(StarMapService._normalizar_ra(ra1, centro_ra))
                ra2 = float(StarMapService._normalizar_ra(ra2, centro_ra))
                if (
                    max(ra1, ra2) < ra_min
                    or min(ra1, ra2) > ra_max
                    or max(dec1, dec2) < dec_min
                    or min(dec1, dec2) > dec_max
                ):
                    continue
                ax.plot([ra1, ra2], [dec1, dec2],
                        color=color, alpha=0.9, linewidth=2.8,
                        solid_capstyle='round', zorder=4)
                dibujadas += 1
                lin_actuales.append((h1, h2, nombre))

            if not lin_actuales:
                continue

            ra_c, dec_c = StarMapService._centro_constelacion(
                lin_actuales, pos, centro_ra, ra_min, ra_max, dec_min, dec_max
            )
            if ra_c is None:
                continue
            if not (ra_min <= ra_c <= ra_max and dec_min <= dec_c <= dec_max):
                continue

            radio_v = (ra_max - ra_min) / 14
            solapado = any(abs(ra_c - rp) < radio_v and abs(dec_c - dp) < radio_v
                           for rp, dp in nombres_puestos)
            if not solapado:
                ax.text(ra_c, dec_c, nombre, color=color, fontsize=11,
                        ha='center', va='center', alpha=0.95, zorder=5,
                        fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='#0a0a1a', alpha=0.7, edgecolor=color))
                nombres_puestos.add((ra_c, dec_c))

        return dibujadas

    @staticmethod
    def _centro_constelacion(
        lineas, pos, centro_ra=None, ra_min=None, ra_max=None,
        dec_min=None, dec_max=None,
    ) -> tuple:
        """Calcula el centro de una constelación."""
        ras, decs = [], []
        for h1, h2, _ in lineas:
            for h in (h1, h2):
                if h in pos:
                    ra, dec = pos[h]
                    if centro_ra is not None:
                        ra = float(StarMapService._normalizar_ra(ra, centro_ra))
                    if ra_min is not None and ra_max is not None:
                        ra = min(max(ra, ra_min), ra_max)
                    if dec_min is not None and dec_max is not None:
                        dec = min(max(dec, dec_min), dec_max)
                    ras.append(ra)
                    decs.append(dec)
        if ras:
            return float(np.mean(ras)), float(np.mean(decs))
        return None, None

    @staticmethod
    def contar_constelaciones_en_vista(
        lineas, pos, ra_min, ra_max, dec_min, dec_max
    ) -> int:
        nombres = set()
        centro_ra = (ra_min + ra_max) / 2
        for hip_a, hip_b, nombre in lineas:
            if hip_a not in pos or hip_b not in pos:
                continue
            ra_a, dec_a = pos[hip_a]
            ra_b, dec_b = pos[hip_b]
            ra_a = float(StarMapService._normalizar_ra(ra_a, centro_ra))
            ra_b = float(StarMapService._normalizar_ra(ra_b, centro_ra))
            intersects = not (
                max(ra_a, ra_b) < ra_min
                or min(ra_a, ra_b) > ra_max
                or max(dec_a, dec_b) < dec_min
                or min(dec_a, dec_b) > dec_max
            )
            if intersects:
                nombres.add(nombre)
        return len(nombres)

    # ── Dibujar nombres de estrellas (visible en ambas vistas) ───
    # ── Dibujar nombres de estrellas (visible en ambas vistas) ───
    @staticmethod
    def dibujar_nombres_estrellas(ax, estrellas, nombres, ra_min, ra_max, dec_min, dec_max, zoom=False):
        """Agrega nombres de estrellas brillantes en AMBAS vistas."""
        if not nombres:
            return
        
        contador = 0
        for row in estrellas:
            try:
                ra = float(StarMapService._normalizar_ra(
                    float(row['RAICRS']), (ra_min + ra_max) / 2
                ))
                dec = float(row['DEICRS'])
                
                if not (ra_min <= ra <= ra_max and dec_min <= dec <= dec_max):
                    continue
                
                hip = int(row['HIP']) if not np.ma.is_masked(row['HIP']) else None
                if hip is None or hip not in nombres:
                    continue
                
                nombre = nombres[hip]
                # Filtrar nombres que son solo números o muy cortos
                if not nombre or nombre.isdigit() or len(nombre) < 2:
                    continue
                
                # Solo mostrar estrellas brillantes (magnitud < 4.5)
                mag = row['Vmag'] if 'Vmag' in row.colnames and not np.ma.is_masked(row['Vmag']) else 99
                if mag > 4.5:
                    continue
                
                # Tamaño de fuente según zoom
                fontsize = 9 if zoom else 7
                # Offset para evitar solapamiento
                offset = 0.05 if zoom else 0.08
                ax.text(ra + offset, dec + offset, nombre,
                        fontsize=fontsize, color='#ffcc44', alpha=0.95,
                        weight='bold', style='italic',
                        bbox=dict(boxstyle='round,pad=0.15', facecolor='#000000', 
                                alpha=0.7, edgecolor='#ffaa33', linewidth=0.5))
                contador += 1
            except (ValueError, TypeError, AttributeError):
                continue
        
        if contador > 0:
            StarMapService._log(f"Nombres mostrados: {contador}")

    # ── Configurar subplot ──────────────────────────────────────
    @staticmethod
    def _config_subplot(ax, ra_min, ra_max, dec_min, dec_max, titulo: str):
        """Configura el aspecto de cada subplot."""
        ax.set_facecolor('#0a0a1a')
        ax.set_xlim(ra_max, ra_min)
        ax.set_ylim(dec_min, dec_max)

        # Grid y líneas
        rango_ra = ra_max - ra_min
        i_ra = max(5, int(rango_ra / 6))
        for ra in np.arange(int(ra_min / i_ra) * i_ra, ra_max + i_ra, i_ra):
            if ra_min <= ra <= ra_max:
                ax.axvline(x=ra, color='#1a3d4d', alpha=0.4, linewidth=0.6)
                ax.text(ra, dec_max - (dec_max - dec_min) * 0.02, f'{ra % 360:.0f}°',
                        ha='center', va='top', color='#66b3ff', fontsize=8, alpha=0.7)

        rango_dec = dec_max - dec_min
        i_dec = max(5, int(rango_dec / 6))
        for dec in np.arange(int(dec_min / i_dec) * i_dec, dec_max + i_dec, i_dec):
            if dec_min <= dec <= dec_max:
                ax.axhline(y=dec, color='#1a3d4d', alpha=0.4, linewidth=0.6)
                ax.text(ra_max - (ra_max - ra_min) * 0.01, dec, f'{dec:.0f}°',
                        ha='right', va='center', color='#66ff99', fontsize=8, alpha=0.7)

        ax.grid(True, color='#1a3d4d', alpha=0.3, linewidth=0.5, linestyle='-')
        ax.set_xlabel('Ascensión Recta (°)', color='#66b3ff', fontsize=10, fontweight='bold')
        ax.set_ylabel('Declinación (°)', color='#66ff99', fontsize=10, fontweight='bold')
        ax.tick_params(colors='#888888', labelsize=8)
        ax.set_title(titulo, color='#ffffff', fontsize=13, pad=12, fontweight='bold')

    # ── Generar mapa principal ──────────────────────────────────
    @staticmethod
    def generar(
        ra_c: float,
        dec_c: float,
        radio: float,
        coordenadas_locales: list[tuple[float, float]] | None = None,
        enriquecer_nombres: bool = False,
    ) -> tuple:
        """
        Genera el mapa estelar.
        Retorna (base64_png, mensaje).
        """
        if not ASTROPY_AVAILABLE and coordenadas_locales:
            return StarMapService._generar_mapa_local(
                ra_c, dec_c, radio, coordenadas_locales
            )
        if not ASTROPY_AVAILABLE:
            return None, "Instala astropy para leer el catálogo HIP local."

        try:
            # Configurar estilo oscuro
            plt.style.use('dark_background')
            plt.rcParams.update({
                'figure.facecolor': '#0a0a1a',
                'axes.facecolor': '#0a0a1a',
                'font.size': 10,
                'text.color': '#ffffff',
            })

            StarMapService._log(f"Generando mapa para RA={ra_c}, Dec={dec_c}, Radio={radio}")

            # El catálogo local es la fuente principal; VizieR solo enriquece nombres si se solicita.
            estrellas, nombres_estrellas, error_catalogo = (
                StarMapService.cargar_catalogo_local()
            )
            fuente_catalogo = "Hipparcos local"
            advertencias = []
            if estrellas is None and ASTRO_AVAILABLE:
                estrellas, nombres_estrellas, error_vizier = (
                    StarMapService.cargar_catalogo(ra_c, dec_c, radio)
                )
                if estrellas is not None:
                    fuente_catalogo = "VizieR (respaldo)"
                    if error_vizier:
                        advertencias.append(error_vizier)
                else:
                    error_catalogo = f"{error_catalogo} {error_vizier}".strip()
            lineas = StarMapService.cargar_fab()
            pos = StarMapService.posiciones_hip(estrellas)

            if estrellas is None or len(estrellas) == 0:
                if coordenadas_locales:
                    image, mensaje = StarMapService._generar_mapa_local(
                        ra_c, dec_c, radio, coordenadas_locales)
                    if error_catalogo:
                        mensaje = f"{mensaje}\n{error_catalogo}"
                    return image, mensaje
                return None, error_catalogo or "No se encontraron estrellas en el catálogo."

            if enriquecer_nombres and VIZIER_AVAILABLE:
                coord = SkyCoord(ra=ra_c * u.degree, dec=dec_c * u.degree)
                nombres_vizier, error_nombres = (
                    StarMapService._cargar_nombres_estrellas(
                        coord, max(35, radio * 70)
                    )
                )
                nombres_estrellas.update(nombres_vizier)
                if error_nombres:
                    advertencias.append(error_nombres)
            elif enriquecer_nombres:
                advertencias.append(
                    "astroquery no está instalado; se muestran los nombres locales."
                )

            StarMapService._log(f"Nombres disponibles para mostrar: {len(nombres_estrellas)}")

            # Crear figura con dos subplots
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(22, 11), facecolor='#0a0a1a', dpi=120)
            fig.suptitle(
                f'Mapa Estelar — {fuente_catalogo} (J1991.25) + detecciones CORR',
                color='#ffffff', fontsize=18,
                fontweight='bold', y=0.96,
            )

            # ── Vista panorámica ──────────────────────────────
            rv = max(35, radio * 70)
            StarMapService._config_subplot(ax1, ra_c - rv, ra_c + rv, dec_c - rv, dec_c + rv, '🌌 Vista Panorámica')
            StarMapService.dibujar_estrellas(ax1, estrellas, nombres_estrellas,
                                             ra_c - rv, ra_c + rv, dec_c - rv, dec_c + rv, zoom=False)
            n_lineas = StarMapService.dibujar_constelaciones(
                ax1, lineas, pos, ra_c - rv, ra_c + rv, dec_c - rv, dec_c + rv
            )
            StarMapService.dibujar_nombres_estrellas(ax1, estrellas, nombres_estrellas,
                                                     ra_c - rv, ra_c + rv, dec_c - rv, dec_c + rv, zoom=False)
            n_corr = StarMapService.dibujar_coordenadas_locales(
                ax1, coordenadas_locales, ra_c, ra_c - rv, ra_c + rv,
                dec_c - rv, dec_c + rv,
            )

            # Marcar centro
            ax1.plot(ra_c, dec_c, 'o', markersize=10, markerfacecolor='#ff6b6b',
                     markeredgecolor='#ff9999', linewidth=2, alpha=0.9, zorder=7)

            # ── Vista zoom (detallada) ────────────────────────
            rz = max(5, radio * 5)
            StarMapService._config_subplot(ax2, ra_c - rz, ra_c + rz, dec_c - rz, dec_c + rz, '🔭 Campo Detallado')
            StarMapService.dibujar_estrellas(ax2, estrellas, nombres_estrellas,
                                             ra_c - rz, ra_c + rz, dec_c - rz, dec_c + rz, zoom=True)
            StarMapService.dibujar_constelaciones(ax2, lineas, pos, ra_c - rz, ra_c + rz, dec_c - rz, dec_c + rz)
            StarMapService.dibujar_nombres_estrellas(ax2, estrellas, nombres_estrellas,
                                                     ra_c - rz, ra_c + rz, dec_c - rz, dec_c + rz, zoom=True)
            StarMapService.dibujar_coordenadas_locales(
                ax2, coordenadas_locales, ra_c, ra_c - rz, ra_c + rz,
                dec_c - rz, dec_c + rz,
            )

            # Campo de observación - CÍRCULO ROJO MUY VISIBLE
            c_glow = plt.Circle((ra_c, dec_c), radio * 1.08, fill=False,
                                edgecolor='#ff0000', alpha=0.3, linewidth=4, zorder=8)
            ax2.add_patch(c_glow)
            
            c_main = plt.Circle((ra_c, dec_c), radio, fill=False,
                                edgecolor='#ff3333', alpha=1.0, linewidth=3.5, zorder=9)
            ax2.add_patch(c_main)
            
            c_inner = plt.Circle((ra_c, dec_c), radio * 0.97, fill=False,
                                 edgecolor='#ff8888', alpha=0.5, linewidth=1.5, linestyle='--', zorder=9)
            ax2.add_patch(c_inner)

            # Centro con cruz
            ax2.plot(ra_c, dec_c, 'o', markersize=16, markerfacecolor='#ff3333',
                     markeredgecolor='#ffffff', linewidth=2.5, alpha=1.0, zorder=10)
            cs = radio * 0.2
            ax2.plot([ra_c - cs, ra_c + cs], [dec_c, dec_c], color='#ff6666', linewidth=2.5, alpha=0.9, zorder=9)
            ax2.plot([ra_c, ra_c], [dec_c - cs, dec_c + cs], color='#ff6666', linewidth=2.5, alpha=0.9, zorder=9)

            # Etiqueta
            ax2.text(ra_c, dec_c - radio * 1.5, '🔭 CAMPO DE OBSERVACIÓN', ha='center', va='center',
                     color='#ff6666', fontsize=11, fontweight='bold', alpha=1.0, zorder=10,
                     bbox=dict(boxstyle='round,pad=0.4', facecolor='#0a0a1a', alpha=0.9,
                               edgecolor='#ff3333', linewidth=2))

            # Leyenda
            from matplotlib.lines import Line2D
            ley = [
                Line2D([0], [0], color='#ff3333', linewidth=3.5, label='🔭 Campo de Observación'),
                Line2D([0], [0], color='#00d4aa', linewidth=2.8, label='✨ Constelaciones'),
                Line2D([0], [0], marker='o', color='w', markerfacecolor='#ffffff',
                       markersize=6, linewidth=0, label='⭐ Estrellas'),
                Line2D([0], [0], marker='o', color='w', markerfacecolor='#ffaa33',
                       markersize=8, linewidth=0, label='🌟 Estrellas con nombre'),
                Line2D([0], [0], marker='x', color='#ff70d0',
                       markersize=7, linewidth=0, label='× Estrellas detectadas (CORR)')
            ]
            ax2.legend(handles=ley, loc='upper left', fontsize=9, facecolor='#0a0a1a',
                       edgecolor='#555555', labelcolor='#cccccc', framealpha=0.95)

            plt.tight_layout()
            plt.subplots_adjust(top=0.92)

            # Guardar imagen
            buf = io.BytesIO()
            fig.savefig(buf, format='png', dpi=140, bbox_inches='tight',
                        facecolor='#0a0a1a', edgecolor='none', pad_inches=0.1)
            plt.close(fig)
            buf.seek(0)

            b64 = base64.b64encode(buf.read()).decode('utf-8')
            n_estrellas = len(estrellas)
            n_con_nombre = len(nombres_estrellas) if nombres_estrellas else 0
            n_constelaciones = StarMapService.contar_constelaciones_en_vista(
                lineas, pos, ra_c - rv, ra_c + rv, dec_c - rv, dec_c + rv
            )
            etiqueta_constelaciones = (
                "constelación" if n_constelaciones == 1 else "constelaciones"
            )

            mensaje = (
                f"Mapa generado con {fuente_catalogo} (J1991.25) • "
                f"{n_estrellas} estrellas HIP • "
                f"{n_corr} estrellas CORR visibles • "
                f"{n_con_nombre} con nombre • "
                f"{n_constelaciones} {etiqueta_constelaciones} • "
                f"{n_lineas} conexiones de constelación visibles"
            )
            if advertencias:
                mensaje += "\nAviso: " + " ".join(advertencias)
            return b64, mensaje

        except Exception as e:
            plt.close('all')
            import traceback
            traceback.print_exc()
            return None, f"Error: {str(e)}"

    @staticmethod
    def _generar_mapa_local(
        ra_c: float,
        dec_c: float,
        radio: float,
        coordenadas: list[tuple[float, float]],
    ) -> tuple[str | None, str]:
        """Dibuja posiciones del archivo CORR cuando VizieR no responde."""
        coords = np.asarray(coordenadas, dtype=float)
        if coords.ndim != 2 or coords.shape[1] != 2:
            return None, "Las coordenadas locales no tienen el formato esperado."
        coords = coords[
            np.isfinite(coords).all(axis=1)
            & (coords[:, 0] >= 0)
            & (coords[:, 0] <= 360)
            & (coords[:, 1] >= -90)
            & (coords[:, 1] <= 90)
        ]
        if not len(coords):
            return None, "El archivo CORR no contiene coordenadas locales válidas."
        coords[:, 0] = StarMapService._normalizar_ra(coords[:, 0], ra_c)

        fig, (ax1, ax2) = plt.subplots(
            1, 2, figsize=(18, 9), facecolor="#0a0a1a")
        for ax, half_width, title in (
            (ax1, max(0.5, radio * 4), "Estrellas del archivo CORR"),
            (ax2, max(radio * 1.5, 0.02), "Campo de observación"),
        ):
            ax.set_facecolor("#0a0a1a")
            ax.scatter(
                coords[:, 0], coords[:, 1],
                s=24, color="#ffffff", edgecolors="#ffcc88",
                linewidths=0.3, alpha=0.9, zorder=3,
            )
            ax.set_xlim(ra_c + half_width, ra_c - half_width)
            ax.set_ylim(
                max(-90, dec_c - half_width),
                min(90, dec_c + half_width),
            )
            ax.grid(color="#1a3d4d", alpha=0.4, linestyle="--")
            ax.tick_params(colors="#aaaaaa")
            ax.set_xlabel("Ascensión Recta (°)", color="#66b3ff")
            ax.set_ylabel("Declinación (°)", color="#66ff99")
            ax.set_title(title, color="white")

        ax2.add_patch(plt.Circle(
            (ra_c, dec_c), radio, fill=False,
            edgecolor="#ff3333", linewidth=2.5, zorder=4))
        ax2.scatter(
            [ra_c], [dec_c], marker="+", s=100,
            color="#ff6666", linewidths=2, zorder=5)
        fig.suptitle(
            "Mapa estelar local (sin catálogo HIP; constelaciones no disponibles)",
            color="white",
        )
        fig.tight_layout()
        buffer = io.BytesIO()
        fig.savefig(
            buffer, format="png", dpi=130,
            bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        image = base64.b64encode(buffer.getvalue()).decode("ascii")
        return image, (
            f"Mapa local generado • {len(coords)} estrellas del archivo CORR. "
            "No se pudieron trazar constelaciones sin el catálogo HIP."
        )

    # ── API pública asíncrona ───────────────────────────────────
    @staticmethod
    def generar_async(ra_c: float, dec_c: float, radio: float, on_done) -> threading.Thread:
        """Lanza generación en hilo separado."""
        def _run():
            b64, msg = StarMapService.generar(ra_c, dec_c, radio)
            on_done(b64, msg)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return t