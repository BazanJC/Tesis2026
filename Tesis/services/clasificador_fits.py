import pandas as pd
import numpy as np
from astropy.io import fits
from astropy.stats import sigma_clipped_stats
from photutils.detection import DAOStarFinder
from scipy import ndimage
from skimage.transform import resize
import joblib
import pickle
import os
import glob
from datetime import datetime


class FitsClassifier:

    def __init__(self, model_path="modelIA/modelo_xgboost.pkl"):
        self.model            = None
        self.feature_names    = None
        self.categorias       = None
        self.resultados_batch = []
        self.folder_path      = None
        self.cargar_modelo(model_path)

    # ── Carga del modelo ──────────────────────────────────────
    def cargar_modelo(self, ruta):
        try:
            # Soporta tanto joblib como pickle
            try:
                data = joblib.load(ruta)
            except Exception:
                with open(ruta, 'rb') as f:
                    data = pickle.load(f)

            self.model         = data['modelo']
            self.feature_names = data['feature_names']
            self.categorias    = data['clases']

            print(f"✅ Modelo cargado | "
                  f"{len(self.feature_names)} features | "
                  f"clases: {self.categorias}")
            return True
        except Exception as e:
            print(f"❌ Error al cargar modelo: {e}")
            return False

    # ── Detección auto-calibrada (igual que en Colab) ─────────
    def detectar_estrellas(self, imagen, median, std):
        img       = (imagen - median) / (std + 1e-6)
        sharpness = np.var(ndimage.laplace(img))
        snr       = np.mean(img)

        # fwhm adaptativo
        if sharpness > 5:
            fwhm_est = 2.0
        elif sharpness > 2:
            fwhm_est = 3.0
        else:
            fwhm_est = 4.5

        # threshold adaptativo
        if snr > 1:
            threshold = 2.5 * std
        elif snr > 0.5:
            threshold = 3.0 * std
        else:
            threshold = 4.0 * std

        # sharplo/roundlo adaptativos
        if sharpness < 2:
            sharplo, sharphi = 0.1, 1.2
            roundlo, roundhi = -1.5, 1.5
        else:
            sharplo, sharphi = 0.2, 1.0
            roundlo, roundhi = -1.0, 1.0

        try:
            daofind = DAOStarFinder(
                fwhm=fwhm_est,
                threshold=threshold,
                sharplo=sharplo,
                sharphi=sharphi,
                roundlo=roundlo,
                roundhi=roundhi,
            )
            sources = daofind(imagen - median)

            if sources is None:
                return 0, 0, fwhm_est, 0

            num = len(sources)
            if num == 0:
                return 0, 0, fwhm_est, 1

            flux_mean = float(np.mean(sources['flux'])) \
                        if 'flux' in sources.colnames else 0.0
            return num, flux_mean, fwhm_est, 2

        except Exception:
            return 0, 0, fwhm_est, -1

    # ── Extracción de features ──
    def extraer_metadata(self, file_path: str) -> dict:
        """Extrae fecha, tiempo_exp, instrumento, filtro, objeto del header."""
        metadata = {
            'fecha_obs':   'N/A',
            'fecha':       'N/A',
            'tiempo_exp':  0.0,
            'instrumento': 'N/A',
            'filtro':      'N/A',
            'objeto':      'N/A',
        }
        try:
            with fits.open(file_path, memmap=False) as hdul:
                header = hdul[0].header

                metadata['fecha_obs']   = header.get('DATE-OBS', 'N/A')
                metadata['fecha']       = header.get('DATE-OBS', 'N/A')
                metadata['instrumento'] = header.get('INSTRUME', 'N/A')
                metadata['objeto']      = header.get('OBJECT',   'N/A')

                for kw in ['EXPTIME', 'EXPOSURE', 'EXP_TIME']:
                    if kw in header:
                        metadata['tiempo_exp'] = float(header[kw])
                        break

                for kw in ['FILTER', 'FILTRE', 'FILTRO']:
                    if kw in header:
                        metadata['filtro'] = header[kw]
                        break

        except Exception as e:
            print(f"Error al extraer metadatos de {file_path}: {e}")

        return metadata
    def extraer_features(self, imagen):
        features = {}
        imagen   = np.nan_to_num(imagen)

        mean, median, std = sigma_clipped_stats(imagen, sigma=3.0)
        std = max(std, 1e-6)

        num, flux, fwhm, flag = self.detectar_estrellas(imagen, median, std)

        features.update({
            'mean':           mean,
            'std':            std,
            'snr':            mean / std,
            'num_sources':    num,
            'flux_mean':      flux,
            'fwhm_auto':      fwhm,
            'detection_flag': flag,
        })

        # Borrosidad
        gaussian          = ndimage.gaussian_filter(imagen, sigma=1)
        features['blur']      = float(np.mean(np.abs(imagen - gaussian)))
        features['sharpness'] = float(np.var(ndimage.laplace(imagen)))

        # Gradiente
        gx, gy             = np.gradient(imagen)
        features['gradient'] = float(np.mean(np.sqrt(gx**2 + gy**2)))

        # FFT
        fft_shift = np.fft.fftshift(np.fft.fft2(imagen))
        magnitude = np.abs(fft_shift)
        h, w      = imagen.shape
        cy, cx    = h // 2, w // 2
        r         = min(h, w) // 8
        mask      = np.zeros_like(imagen, dtype=bool)
        mask[cy-r:cy+r, cx-r:cx+r] = True
        high = magnitude[~mask]
        low  = magnitude[mask]
        features['hf_energy'] = float(np.mean(high))
        features['hf_ratio']  = float(np.mean(high) / (np.mean(low) + 1e-6))

        # Local
        features['local_std'] = float(
            np.std(ndimage.uniform_filter(imagen, size=5))
        )

        # Tenengrad
        sx = ndimage.sobel(imagen, axis=0)
        sy = ndimage.sobel(imagen, axis=1)
        features['tenengrad'] = float(np.mean(sx**2 + sy**2))

        # Entropía
        hist, _ = np.histogram(imagen, bins=50)
        hist    = hist / (np.sum(hist) + 1e-6)
        features['entropy'] = float(-np.sum(hist * np.log2(hist + 1e-9)))

        # ── Embedding 16x16 (igual que en Colab) ─────────────
        # CRÍTICO: el modelo fue entrenado con features + embedding
        img_small = resize(imagen, (16, 16)).flatten()  # 256 valores

        return pd.Series(features), img_small

    # ── Procesar un archivo FITS ──────────────────────────────
    def procesar_fits(self, file_path):
        try:
            with fits.open(file_path, memmap=False) as hdul:
                img = hdul[0].data
                if img is None:
                    return None, None
                if img.ndim > 2:
                    img = img[0]

                features, img_small = self.extraer_features(img)

                feat_vec = np.array(
                    [features.get(f, 0) for f in self.feature_names]
                )
                X = np.hstack([feat_vec, img_small]).reshape(1, -1)

                probs = self.model.predict_proba(X)[0]
                pred  = np.argmax(probs)

                if probs[1] > 0.40:
                    pred = 1

            # ← Extrae metadatos en llamada separada
            meta = self.extraer_metadata(file_path)

            return {
                'archivo':       os.path.basename(file_path),
                'ruta_completa': file_path,
                'categoria':     self.categorias[pred],
                'probabilidad':  float(np.max(probs) * 100),
                'num_estrellas': int(features.get('num_sources', 0)),
                'sharpness':     float(features.get('sharpness', 0)),
                'hf_ratio':      float(features.get('hf_ratio', 0)),
                'tenengrad':     float(features.get('tenengrad', 0)),
                'snr':           float(features.get('snr', 0)),
                'blur':          float(features.get('blur', 0)),
                # ← metadatos del header
                'fecha_obs':     meta['fecha_obs'],
                'fecha':         meta['fecha'],
                'tiempo_exp':    meta['tiempo_exp'],
                'instrumento':   meta['instrumento'],
                'filtro':        meta['filtro'],
                'objeto':        meta['objeto'],
            }, img

        except Exception as e:
            print(f"Error al procesar {file_path}: {e}")
            return None, None
    # ── Procesar directorio ───────────────────────────────────
    def procesar_directorio(self, ruta_dir, callback_progreso=None):
        self.folder_path = ruta_dir
        archivos = []
        for pat in ['*.fits', '*.fit', '*.fts']:
            archivos.extend(glob.glob(os.path.join(ruta_dir, pat)))

        if not archivos:
            return []

        resultados = []
        total      = len(archivos)

        for i, archivo in enumerate(archivos):
            try:
                if callback_progreso:
                    callback_progreso(
                        (i + 1) / total,
                        f"Procesando {i+1} de {total}: "
                        f"{os.path.basename(archivo)}"
                    )
                resultado, _ = self.procesar_fits(archivo)
                if resultado:
                    resultados.append(resultado)
            except Exception as e:
                print(f"Error: {archivo}: {e}")

        self.resultados_batch = resultados
        return resultados

    # ── Guardar CSV ───────────────────────────────────────────
    def guardar_resultados_csv(self, resultados=None, ruta=None):
        if resultados is None:
            resultados = self.resultados_batch
        if not resultados:
            return None

        try:
            directorio_base    = self.folder_path or os.getcwd()
            carpeta_resultados = os.path.join(
                directorio_base, "resultados_fits"
            )
            os.makedirs(carpeta_resultados, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            ruta_csv  = os.path.join(
                carpeta_resultados,
                f"resultados_fits_{timestamp}.csv"
            )

            # ← columnas completas incluyendo metadatos
            columnas = [
                'archivo', 'categoria', 'probabilidad', 'num_estrellas',
                'sharpness', 'hf_ratio', 'tenengrad', 'snr', 'blur',
                'fecha_obs', 'fecha', 'tiempo_exp',
                'instrumento', 'filtro', 'objeto',
            ]

            df   = pd.DataFrame(resultados)
            cols = [c for c in columnas if c in df.columns]
            df[cols].to_csv(ruta_csv, index=False)

            return ruta_csv

        except Exception as e:
            print(f"Error al guardar CSV: {e}")
            return None

    # ── Liberar memoria ───────────────────────────────────────
    def liberar(self):
        try:
            self.model            = None
            self.feature_names    = None
            self.categorias       = None
            self.resultados_batch = []
            import gc
            gc.collect()
            print("✅ Clasificador liberado de memoria")
        except Exception as e:
            print(f"Error al liberar: {e}")

    def get_resultados(self):
        return self.resultados_batch