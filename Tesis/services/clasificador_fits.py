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
from datetime import datetime, timedelta
from pathlib import Path

class FitsClassifier:

    def __init__(self, model_path=None):
        self.model            = None
        self.feature_names    = None
        self.categorias       = None
        self.resultados_batch = []
        self.folder_path      = None
        default_model = Path(__file__).resolve().parents[1] / "modelIA" / "modelo_xgboost.pkl"
        resolved_model = (
            Path(model_path)
            if model_path is not None
            else default_model
        )
        if not resolved_model.is_absolute():
            resolved_model = Path(__file__).resolve().parents[1] / resolved_model
        self.cargar_modelo(str(resolved_model))

    # ── Carga del modelo ──────────────────────────────────────
    def cargar_modelo(self, ruta):
        model_path = Path(ruta).resolve()
        if not model_path.is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo de clasificación: {model_path}"
            )

        try:
            try:
                data = joblib.load(model_path)
            except Exception:
                with model_path.open('rb') as f:
                    data = pickle.load(f)

            self.model         = data['modelo']
            self.feature_names = data['feature_names']
            self.categorias    = data['clases']

            if (
                self.model is None
                or not self.feature_names
                or not self.categorias
            ):
                raise ValueError("El archivo del modelo no contiene datos válidos")

            print(f"✅ Modelo cargado | "
                  f"{len(self.feature_names)} features | "
                  f"clases: {self.categorias}")
            return True
        except Exception as e:
            raise RuntimeError(
                f"No se pudo cargar el modelo {model_path}: {e}"
            ) from e

    # ── Detección auto-calibrada ──────────────────────────────
    def detectar_estrellas(self, imagen, median, std):
        img       = (imagen - median) / (std + 1e-6)
        sharpness = np.var(ndimage.laplace(img))
        snr       = np.mean(img)

        if sharpness > 5:
            fwhm_est = 2.0
        elif sharpness > 2:
            fwhm_est = 3.0
        else:
            fwhm_est = 4.5

        if snr > 1:
            threshold = 2.5 * std
        elif snr > 0.5:
            threshold = 3.0 * std
        else:
            threshold = 4.0 * std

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

    # ── Extracción de metadatos robusta (CORREGIDO) ───────────
    def extraer_metadata(self, file_path: str) -> dict:
        """Extrae de manera inteligente la fecha, hora y parámetros ópticos del header."""
        metadata = {
            'fecha_obs':   'N/A',
            'fecha':       'N/A',
            'hora':        'N/A',      
            'tiempo_exp':  0.0,
            'instrumento': 'N/A',
            'filtro':      'N/A',
            'objeto':      'N/A',
        }
        try:
            with fits.open(file_path, memmap=False) as hdul:
                header = hdul[0].header

                # 1. Intentar con MJD-OBS (Modified Julian Date - Fecha Astronómica de Alta Precisión)
                mjd = header.get('MJD-OBS', header.get('MJD', None))
                if mjd is not None and mjd != 'N/A':
                    try:
                        from astropy.time import Time
                        t_obj = Time(float(mjd), format='mjd')
                        dt_obj = t_obj.datetime
                        metadata['fecha'] = dt_obj.strftime('%Y-%m-%d')
                        metadata['hora'] = dt_obj.strftime('%H:%M:%S')
                        metadata['fecha_obs'] = dt_obj.strftime('%Y-%m-%dT%H:%M:%S')
                    except:
                        pass

                # 2. Si no se resolvió por MJD, analizar el DATE-OBS estándar
                if metadata['fecha'] == 'N/A':
                    date_obs = header.get('DATE-OBS', 'N/A')
                    metadata['fecha_obs'] = str(date_obs)
                    
                    if date_obs != 'N/A':
                        date_str = str(date_obs).strip()
                        if 'T' in date_str: # Formato combinado estándar: YYYY-MM-DDTHH:MM:SS
                            partes = date_str.split('T')
                            metadata['fecha'] = partes[0]
                            metadata['hora'] = partes[1].split('.')[0]
                        elif ' ' in date_str: # Formato con espacio: YYYY-MM-DD HH:MM:SS
                            partes = date_str.split(' ')
                            metadata['fecha'] = partes[0]
                            metadata['hora'] = partes[1].split('.')[0]
                        else:
                            metadata['fecha'] = date_str

                # 3. Si la fecha existe pero la hora sigue vacía (tu caso actual), buscar palabras clave de tiempo separadas
                if metadata['hora'] == 'N/A' or metadata['hora'] == '00:00:00':
                    for kw_time in ['TIME-OBS', 'UT', 'UT-START', 'TIME', 'TIMEUT', 'UTSTART']:
                        if kw_time in header:
                            time_val = str(header[kw_time]).strip()
                            if time_val and time_val != 'N/A':
                                metadata['hora'] = time_val.split('.')[0] # Elimina milisegundos si existen
                                break
                    
                    # Sincronizar campo combinado si logramos rescatar la hora
                    if metadata['fecha'] != 'N/A' and metadata['hora'] != 'N/A':
                        metadata['fecha_obs'] = f"{metadata['fecha']}T{metadata['hora']}"

                # Extraer parámetros complementarios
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

        gaussian          = ndimage.gaussian_filter(imagen, sigma=1)
        features['blur']      = float(np.mean(np.abs(imagen - gaussian)))
        features['sharpness'] = float(np.var(ndimage.laplace(imagen)))

        gx, gy             = np.gradient(imagen)
        features['gradient'] = float(np.mean(np.sqrt(gx**2 + gy**2)))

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

        features['local_std'] = float(np.std(ndimage.uniform_filter(imagen, size=5)))

        sx = ndimage.sobel(imagen, axis=0)
        sy = ndimage.sobel(imagen, axis=1)
        features['tenengrad'] = float(np.mean(sx**2 + sy**2))

        hist, _ = np.histogram(imagen, bins=50)
        hist    = hist / (np.sum(hist) + 1e-6)
        features['entropy'] = float(-np.sum(hist * np.log2(hist + 1e-9)))

        img_small = resize(imagen, (16, 16)).flatten()

        return pd.Series(features), img_small

    def procesar_fits(self, file_path):
        try:
            with fits.open(file_path, memmap=False) as hdul:
                img = hdul[0].data
                if img is None:
                    return None, None
                if img.ndim > 2:
                    img = img[0]

                features, img_small = self.extraer_features(img)

                feat_vec = np.array([features.get(f, 0) for f in self.feature_names])
                X = np.hstack([feat_vec, img_small]).reshape(1, -1)

                probs = self.model.predict_proba(X)[0]
                pred  = np.argmax(probs)

                if probs[1] > 0.40:
                    pred = 1

            meta = self.extraer_metadata(file_path)

            return {
                'archivo':        os.path.basename(file_path),
                'ruta_completa':  file_path,
                'categoria':      self.categorias[pred],
                'probabilidad':   float(np.max(probs) * 100),
                'num_estrellas':  int(features.get('num_sources', 0)),
                'sharpness':      float(features.get('sharpness', 0)),
                'hf_ratio':       float(features.get('hf_ratio', 0)),
                'tenengrad':      float(features.get('tenengrad', 0)),
                'snr':            float(features.get('snr', 0)),
                'blur':           float(features.get('blur', 0)),
                'fecha_obs':      meta['fecha_obs'],
                'fecha':          meta['fecha'],
                'hora':           meta['hora'],
                'tiempo_exp':     meta['tiempo_exp'],
                'instrumento':    meta['instrumento'],
                'filtro':         meta['filtro'],
                'objeto':         meta['objeto'],
            }, img

        except Exception as e:
            print(f"Error al procesar {file_path}: {e}")
            return None, None

    # ── Procesar directorio con corrección temporal (CORREGIDO) ──
    def procesar_directorio(self, ruta_dir, callback_progreso=None):
        self.folder_path = ruta_dir
        archivos = []
        for pat in ['*.fits', '*.fit', '*.fts']:
            archivos.extend(glob.glob(os.path.join(ruta_dir, pat)))

        if not archivos:
            return []

        # 🌟 CRÍTICO: Ordenar los archivos secuencialmente por nombre para respetar la línea de tiempo
        archivos = sorted(archivos)

        resultados = []
        total      = len(archivos)

        for i, archivo in enumerate(archivos):
            try:
                if callback_progreso:
                    callback_progreso(
                        (i + 1) / total,
                        f"Procesando {i+1} de {total}: {os.path.basename(archivo)}"
                    )
                resultado, _ = self.procesar_fits(archivo)
                if resultado:
                    resultados.append(resultado)
            except Exception as e:
                print(f"Error: {archivo}: {e}")

        # 🌟 SISTEMA DE RECONSTRUCCIÓN TEMPORAL INTELLIGENT ANTI-COLLAPSE
        if resultados:
            horas_extraidas = [r['hora'] for r in resultados]
            # Si el 90% o más de las imágenes marcan exactamente la misma hora (ej. '00:00:00'), aplicamos el parche secuencial
            if len(horas_extraidas) > 1 and horas_extraidas.count(horas_extraidas[0]) / len(horas_extraidas) > 0.9:
                print("\n⚠️ Alerta de Datos: Se detectó un colapso temporal en los encabezados FITS (faltan las horas).")
                print("⚡ Reconstruyendo de manera matemática la línea de tiempo basada en los tiempos de exposición...")
                
                try:
                    hora_base = datetime.strptime(resultados[0]['hora'], "%H:%M:%S")
                except:
                    hora_base = datetime.strptime("00:00:00", "%H:%M:%S")
                
                segundos_acumulados = 0.0
                for res in resultados:
                    tiempo_actual = hora_base + timedelta(seconds=int(segundos_acumulados))
                    res['hora'] = tiempo_actual.strftime("%H:%M:%S")
                    res['fecha_obs'] = f"{res['fecha']}T{res['hora']}"
                    
                    # Sumamos el tiempo de exposición de la toma + 4 segundos estimados de descarga/guardado del sensor
                    t_exp = res.get('tiempo_exp', 60.0)
                    if t_exp <= 0: t_exp = 60.0
                    segundos_acumulados += (t_exp + 4.0)

                print("✅ Línea de tiempo recalculada con éxito para la serie temporal.")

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
            carpeta_resultados = os.path.join(directorio_base, "resultados_fits")
            os.makedirs(carpeta_resultados, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            ruta_csv  = os.path.join(carpeta_resultados, f"resultados_fits_{timestamp}.csv")

            columnas = [
                'archivo', 'categoria', 'probabilidad', 'num_estrellas',
                'sharpness', 'hf_ratio', 'tenengrad', 'snr', 'blur',
                'fecha_obs', 'fecha', 'hora', 'tiempo_exp',  
                'instrumento', 'filtro', 'objeto',
            ]

            df   = pd.DataFrame(resultados)
            cols = [c for c in columnas if c in df.columns]
            df[cols].to_csv(ruta_csv, index=False)

            return ruta_csv

        except Exception as e:
            print(f"Error al guardar CSV: {e}")
            return None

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