import os
import tempfile
import threading
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from astropy.io import fits
from astropy.visualization import ZScaleInterval, ImageNormalize, LinearStretch
from astropy.time import Time


class FitsProcessor:
    """Procesamiento optimizado de archivos FITS → PNG temporal."""

    # Cache de imágenes procesadas — evita reprocesar la misma imagen
    _cache: dict = {}
    _cache_lock  = threading.Lock()
    MAX_CACHE    = 5  # máximo de imágenes en cache

    @staticmethod
    def get_fits_files(folder_path: str) -> list:
        if not folder_path or not os.path.isdir(folder_path):
            return []
        return [f for f in os.listdir(folder_path)
                if f.lower().endswith((".fits", ".fit", ".fts"))]

    @staticmethod
    def extract_header_info(hdulist) -> dict:
        header = hdulist[0].header
        info   = {}
        info["BITPIX"] = header.get("BITPIX", "N/A")
        info["NAXIS"]  = header.get("NAXIS",  "N/A")
        info["NAXIS1"] = header.get("NAXIS1", "N/A")
        info["NAXIS2"] = header.get("NAXIS2", "N/A")

        date_obs = header.get("DATE-OBS")
        if date_obs:
            try:
                t = Time(date_obs, format='isot', scale='utc')
                info["DATE-OBS"] = date_obs
                info["JD"]       = t.jd
            except Exception:
                info["DATE-OBS"] = date_obs
                info["JD"]       = "N/A"
        else:
            info["DATE-OBS"] = "N/A"
            info["JD"]       = "N/A"

        for key in ["TELESCOP", "INSTRUME", "OBSERVER",
                    "EXPTIME", "FILTER", "RA", "DEC",
                    "ALIGNED", "STACKED"]:
            info[key] = header.get(key, "N/A")

        return info

    @staticmethod
    def format_header_info(header_info: dict) -> str:
        h = header_info
        return (
            f"INFORMACIÓN DEL ENCABEZADO FITS\n\n"
            f"BÁSICA\n"
            f"Dimensiones : {h.get('NAXIS1','N/A')} x {h.get('NAXIS2','N/A')}\n"
            f"Bits/píxel  : {h.get('BITPIX','N/A')}\n\n"
            f"FECHA\n"
            f"Fecha obs   : {h.get('DATE-OBS','N/A')}\n"
            f"JD          : {h.get('JD','N/A')}\n"
            f"Observador  : {h.get('OBSERVER','N/A')}\n\n"
            f"EXPOSICIÓN\n"
            f"Tiempo exp  : {h.get('EXPTIME','N/A')} s\n"
            f"Filtro      : {h.get('FILTER','N/A')}\n\n"
            f"COORDENADAS\n"
            f"AR          : {h.get('RA','N/A')}\n"
            f"DEC         : {h.get('DEC','N/A')}\n\n"
            f"INSTRUMENTO\n"
            f"Telescopio  : {h.get('TELESCOP','N/A')}\n"
            f"Instrumento : {h.get('INSTRUME','N/A')}\n"
        )

    @staticmethod
    def _downsample(data: np.ndarray, max_size: int = 1024) -> np.ndarray:
        """
        Reduce la imagen para visualización sin perder calidad visual.
        Para imágenes 10-50MB esto es el mayor speedup.
        """
        h, w = data.shape
        if h <= max_size and w <= max_size:
            return data

        # Factor de reducción manteniendo proporción
        factor = max(h, w) / max_size
        new_h  = max(1, int(h / factor))
        new_w  = max(1, int(w / factor))

        # Usar slicing con paso — más rápido que resize para arrays grandes
        step_h = max(1, h // new_h)
        step_w = max(1, w // new_w)
        return data[::step_h, ::step_w]

    @staticmethod
    def _cache_key(file_path: str, stretch: float, cmap: str) -> str:
        mtime = os.path.getmtime(file_path) if os.path.exists(file_path) else 0
        return f"{file_path}_{stretch}_{cmap}_{mtime}"

    @staticmethod
    def _process_base(file_path: str, stretch: float, cmap: str):
        key = FitsProcessor._cache_key(file_path, stretch, cmap)
        with FitsProcessor._cache_lock:
            if key in FitsProcessor._cache:
                cached = FitsProcessor._cache[key]
                if os.path.exists(cached["path"]):
                    return cached["path"], None, cached["header"]

        try:
            # ✅ memmap=False para imágenes con BZERO/BSCALE/BLANK
            with fits.open(file_path, memmap=False) as hdul:
                header_info = FitsProcessor.extract_header_info(hdul)
                data = hdul[0].data

                if data is None and len(hdul) > 1:
                    data = hdul[1].data
                if data is None:
                    return None, "No hay datos de imagen.", None

                if data.ndim > 2:
                    data = data[0]

                # ✅ float32 para velocidad
                data = data.astype(np.float32)
                np.nan_to_num(data, copy=False,
                            nan=0.0, posinf=0.0, neginf=0.0)

                data_vis = FitsProcessor._downsample(data, max_size=1024)

                interval = ZScaleInterval(n_samples=1000)
                vmin, vmax = interval.get_limits(data_vis)
                vmid   = (vmin + vmax) / 2
                vrange = (vmax - vmin) * stretch
                norm   = ImageNormalize(
                    vmin=max(0, vmid - vrange / 2),
                    vmax=vmid + vrange / 2,
                    stretch=LinearStretch(),
                )

                fig, ax = plt.subplots(figsize=(6, 6), dpi=100)
                ax.imshow(data_vis, cmap=cmap, origin='lower',
                        norm=norm, interpolation='nearest')
                ax.axis('off')
                fig.tight_layout(pad=0)

                tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.png')
                tmp.close()
                fig.savefig(tmp.name, dpi=100,
                            bbox_inches='tight', pad_inches=0)
                plt.close(fig)

                with FitsProcessor._cache_lock:
                    if len(FitsProcessor._cache) >= FitsProcessor.MAX_CACHE:
                        oldest_key = next(iter(FitsProcessor._cache))
                        old = FitsProcessor._cache.pop(oldest_key, {})
                        old_path = old.get("path")
                        if old_path and os.path.exists(old_path):
                            try:
                                os.unlink(old_path)
                            except Exception:
                                pass

                    FitsProcessor._cache[key] = {
                        "path":   tmp.name,
                        "header": header_info,
                    }

                return tmp.name, None, header_info

        except Exception as e:
            plt.close('all')
            return None, f"Error: {str(e)}", None

    @staticmethod
    def process_fits_image(file_path: str, stretch: float = 1.0):
        return FitsProcessor._process_base(file_path, stretch, 'viridis')

    @staticmethod
    def process_fits_image_grayscale(file_path: str, stretch: float = 1.0):
        return FitsProcessor._process_base(file_path, stretch, 'gray')

    @staticmethod
    def clear_cache():
        """Limpia el cache de imágenes procesadas."""
        with FitsProcessor._cache_lock:
            for entry in FitsProcessor._cache.values():
                path = entry.get("path")
                if path and os.path.exists(path):
                    try:
                        os.unlink(path)
                    except Exception:
                        pass
            FitsProcessor._cache.clear()