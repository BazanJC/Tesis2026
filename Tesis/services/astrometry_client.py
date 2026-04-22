# services/astrometry_client.py

import os
import time
import requests
from datetime import datetime
import pandas as pd
import shutil
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import json


class AstrometryAPI:
    """Clase que gestiona todas las operaciones con la API de Astrometry.net"""

    def __init__(self, api_key="", output_directory=""):
        """
        Inicializa el cliente de Astrometry.net con la API Key especificada.
        """
        self.api_url = "http://nova.astrometry.net/api/"
        self.api_key = api_key
        self.session_token = None
        self.submission_id = None
        self.job_id = None
        self.status_messages = []
        self.calibration_data = None
        self.downloaded_files = []

        # Variables de estado
        self.output_directory = output_directory
        self.current_image = None

        # Asegurar que el directorio de salida exista
        if output_directory:
            os.makedirs(self.output_directory, exist_ok=True)

    def _log(self, message):
        """
        Registra un mensaje con marca de tiempo (para compatibilidad con la nueva interfaz).
        """
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f"[{timestamp}] {message}"
        self.status_messages.append(log_entry)
        print(f"[Astrometry] {message}")
        return log_entry

    def log_message(self, message):
        """Método legacy para registrar mensajes."""
        return self._log(message)

    def get_status_messages(self):
        """Devuelve todos los mensajes de estado registrados."""
        return self.status_messages

    def get_last_message(self):
        """Devuelve el último mensaje de estado registrado."""
        if self.status_messages:
            return self.status_messages[-1]
        return ""

    def login(self):
        """
        Inicia sesión en Astrometry.net usando la API Key.
        """
        try:
            self._log(f"Iniciando sesión en Astrometry.net...")
            
            # Usar el formato correcto que funcionaba antes
            response = requests.post(
                f"{self.api_url}login",
                data={"request-json": '{"apikey": "' + self.api_key + '"}'},
                timeout=30
            )
            response.raise_for_status()
            result = response.json()

            if result.get("status") == "success":
                self.session_token = result["session"]
                self._log("✅ Sesión iniciada correctamente")
                return True

            self._log(f"❌ Error al iniciar sesión: {result.get('errormessage', 'Respuesta inválida')}")
            return False

        except requests.exceptions.RequestException as e:
            self._log(f"❌ Error de conexión al iniciar sesión: {e}")
            return False
        except Exception as e:
            self._log(f"❌ Error inesperado al iniciar sesión: {e}")
            return False

    def upload_fits(self, fits_file):
        """
        Sube un archivo FITS a Astrometry.net.
        """
        if not self.session_token:
            self._log("Error: Debe iniciar sesión antes de subir archivos")
            return False

        try:
            self._log(f"Subiendo archivo: {os.path.basename(fits_file)}...")

            # Actualizar la imagen actual
            self.current_image = fits_file

            with open(fits_file, "rb") as file:
                response = requests.post(
                    f"{self.api_url}upload",
                    files={"file": file},
                    data={"request-json": '{"session": "' + self.session_token + '"}'},
                    timeout=120
                )

            response.raise_for_status()
            result = response.json()

            if result.get("status") == "success":
                self.submission_id = result["subid"]
                self._log(f"✅ Archivo FITS subido correctamente. ID de envío: {self.submission_id}")
                return True

            self._log(f"❌ Error al subir el archivo: {result.get('errormessage', 'Respuesta inválida')}")
            return False

        except FileNotFoundError:
            self._log(f"❌ Error: No se encontró el archivo {fits_file}")
            return False
        except requests.exceptions.RequestException as e:
            self._log(f"❌ Error de conexión al subir archivo: {e}")
            return False
        except Exception as e:
            self._log(f"❌ Error inesperado al subir archivo: {e}")
            return False

    def get_job_id(self, max_retries=10, wait_time=5):
        """
        Consulta el ID del trabajo asociado al envío.
        """
        if not self.submission_id:
            self._log("Error: Debe subir un archivo antes de obtener el Job ID")
            return False

        for attempt in range(max_retries):
            try:
                self._log(f"Intentando obtener Job ID (intento {attempt + 1}/{max_retries})...")

                response = requests.get(
                    f"{self.api_url}submissions/{self.submission_id}",
                    timeout=30
                )
                response.raise_for_status()
                result = response.json()

                if result.get("jobs") and result["jobs"][0] is not None:
                    self.job_id = result["jobs"][0]
                    self._log(f"✅ Job ID encontrado: {self.job_id}")
                    return True

                self._log("El servidor aún no ha asignado un Job ID. Reintentando...")

            except requests.exceptions.RequestException as e:
                self._log(f"Error de conexión al consultar Job ID: {e}")
            except Exception as e:
                self._log(f"Error inesperado al consultar Job ID: {e}")

            # Espera incremental entre intentos
            time.sleep(wait_time * (attempt + 1))

        self._log("❌ No se pudo obtener el Job ID después de varios intentos")
        return False

    def wait_for_job_completion(self, max_retries=30, wait_time=10):
        """
        Espera a que el trabajo se complete en Astrometry.net.
        """
        if not self.job_id:
            self._log("Error: Debe obtener un Job ID antes de verificar su estado")
            return False

        for attempt in range(max_retries):
            try:
                self._log(f"Verificando estado del trabajo ({attempt + 1}/{max_retries})...")

                response = requests.get(
                    f"{self.api_url}jobs/{self.job_id}",
                    timeout=30
                )
                response.raise_for_status()

                if response.text.strip() == "":
                    self._log("Respuesta vacía del servidor. Reintentando...")
                    time.sleep(wait_time)
                    continue

                result = response.json()

                if result.get("status") == "success":
                    self._log("✅ ¡Trabajo completado con éxito!")
                    return True
                elif result.get("status") == "solving":
                    self._log("⏳ El trabajo aún está en proceso de resolución...")
                elif result.get("status") == "failure":
                    self._log(f"❌ El trabajo falló: {result.get('errormessage', 'Sin detalles')}")
                    return False

            except requests.exceptions.RequestException as e:
                self._log(f"Error de conexión al verificar estado: {e}")
            except Exception as e:
                self._log(f"Error inesperado al verificar estado: {e}")

            time.sleep(wait_time)

        self._log("❌ Se agotó el tiempo de espera para la resolución del trabajo")
        return False

    def get_calibration_data(self):
        """
        Recupera los datos de calibración astrométrica.
        """
        if not self.job_id:
            self._log("Error: Debe tener un Job ID para obtener datos de calibración")
            return False

        try:
            self._log("Obteniendo datos de calibración astrométrica...")

            response = requests.get(
                f"{self.api_url}jobs/{self.job_id}/calibration",
                timeout=30
            )
            response.raise_for_status()

            self.calibration_data = response.json()

            # Formatear datos para visualización
            if self.calibration_data:
                formatted_data = self._format_calibration_data()
                self._log("✅ Datos de calibración obtenidos correctamente:")
                for key, value in formatted_data.items():
                    self._log(f"  • {key}: {value}")
                return True

            self._log("No se obtuvieron datos de calibración")
            return False

        except requests.exceptions.RequestException as e:
            self._log(f"Error de conexión al obtener calibración: {e}")
            return False
        except Exception as e:
            self._log(f"Error inesperado al obtener calibración: {e}")
            return False

    def _format_calibration_data(self):
        """
        Formatea los datos de calibración para visualización.
        """
        if not self.calibration_data:
            return {}

        # Formatear ascensión recta (RA)
        def format_ra(ra_decimal):
            hours = int(ra_decimal / 15)
            minutes = int((ra_decimal / 15 - hours) * 60)
            seconds = ((ra_decimal / 15 - hours) * 60 - minutes) * 60
            return f"{hours}h {minutes}m {seconds:.1f}s"

        # Formatear declinación (Dec)
        def format_dec(dec_decimal):
            sign = "+" if dec_decimal >= 0 else "-"
            degrees = int(abs(dec_decimal))
            minutes = int((abs(dec_decimal) - degrees) * 60)
            seconds = ((abs(dec_decimal) - degrees) * 60 - minutes) * 60
            return f"{sign}{degrees}° {minutes}' {seconds:.1f}\""

        return {
            "Centro (RA)": format_ra(self.calibration_data.get("ra", 0)),
            "Centro (Dec)": format_dec(self.calibration_data.get("dec", 0)),
            "Radio": f"{self.calibration_data.get('radius', 0):.3f} grados",
            "Orientación": f"{self.calibration_data.get('orientation', 0):.1f}°",
            "Escala de píxel": f"{self.calibration_data.get('pixscale', 0):.3f} arcsec/píxel"
        }

    def get_formatted_calibration_data(self):
        """
        Devuelve los datos de calibración formateados.
        """
        if self.calibration_data:
            return self._format_calibration_data()
        return {}

    def _download_single_file(self, filename, output_dir):
        """
        Descarga un archivo específico usando la lógica que funciona.
        """
        # URLs basadas en el código que funciona
        file_urls = {
            "wcs.fits": f"wcs_file/{self.job_id}",
            "new-image.fits": f"new_fits_file/{self.job_id}",
            "rdls.fits": f"rdls_file/{self.job_id}",
            "solved.axy": f"axy_file/{self.job_id}",
            "corr.fits": f"corr_file/{self.job_id}",
        }

        # Mapear nombres alternativos
        alt_names = {
            "wcs_file.fits": "wcs.fits",
            "new_fits_file.fits": "new-image.fits",
            "rdls_file.fits": "rdls.fits",
            "axy_file.fits": "solved.axy",
            "corr_file.fits": "corr.fits",
        }
        
        # Usar el nombre correcto para la URL
        url_name = alt_names.get(filename, filename)
        
        if url_name not in file_urls:
            self._log(f"Tipo de archivo no reconocido: {filename}")
            return False

        # Construir URL completa
        url = f"http://nova.astrometry.net/{file_urls[url_name]}"
        output_path = os.path.join(output_dir, filename)

        try:
            self._log(f"Descargando {filename}...")

            # Preparar headers para la petición
            headers = {
                'Referer': self.api_url,
                'User-Agent': 'Astrometry-Python-Client/1.0'
            }

            request = Request(url, headers=headers)

            with urlopen(request, timeout=300) as response:
                with open(output_path, 'wb') as output_file:
                    shutil.copyfileobj(response, output_file)

                # Verificar que se descargó correctamente
                file_size = os.path.getsize(output_path)
                if file_size == 0:
                    self._log(f"⚠️ El archivo {filename} está vacío")
                    os.remove(output_path)
                    return False

                self._log(f"✅ {filename} descargado ({file_size / 1024:.1f} KB)")
                return True

        except HTTPError as e:
            if e.code == 404:
                self._log(f"ℹ️ Archivo {filename} no disponible")
            else:
                self._log(f"❌ Error HTTP {e.code} al descargar {filename}")
            return False
        except Exception as e:
            self._log(f"❌ Error al descargar {filename}: {e}")
            if os.path.exists(output_path):
                os.remove(output_path)
            return False

    def download_fits_files(self, output_dir=None):
        """
        Descarga los archivos FITS generados por Astrometry.net.
        """
        if not self.job_id:
            self._log("Error: Debe tener un Job ID para descargar archivos")
            return False

        # Si no se proporciona un directorio específico, usar el predeterminado
        if output_dir is None:
            output_dir = os.path.join(self.output_directory, "astrometry_results")

        # Asegurar que el directorio exista
        os.makedirs(output_dir, exist_ok=True)
        self.downloaded_files = []

        # Lista de archivos a descargar
        files_to_download = [
            "wcs.fits",
            "new-image.fits",
            "rdls.fits",
            "solved.axy",
            "corr.fits"
        ]

        success_count = 0

        for filename in files_to_download:
            if self._download_single_file(filename, output_dir):
                file_path = os.path.join(output_dir, filename)
                self.downloaded_files.append(file_path)
                success_count += 1

        if success_count > 0:
            self._log(f"✅ Se descargaron {success_count} archivos en {output_dir}")
            return True
        else:
            self._log("⚠️ No se pudo descargar ningún archivo")
            return False

    def save_calibration_to_csv(self, csv_path=None, fits_filename=None):
        """
        Guarda los datos de calibración en un archivo CSV.
        """
        if not self.calibration_data:
            self._log("Error: No hay datos de calibración para guardar")
            return False

        # Si no se proporciona una ruta específica, usar la predeterminada
        if csv_path is None:
            csv_path = os.path.join(self.output_directory, "calibracion_astrometrica.csv")

        # Si no se proporciona un nombre de archivo FITS, usar el actual
        if fits_filename is None and self.current_image:
            fits_filename = os.path.basename(self.current_image)
        elif fits_filename is None:
            fits_filename = "unknown_fits_file.fits"

        try:
            # Preparar directorio si no existe
            os.makedirs(os.path.dirname(csv_path), exist_ok=True)

            # Crear un diccionario con los datos a guardar
            data = {
                "Archivo_FITS": fits_filename,
                "RA_decimal": self.calibration_data.get("ra", 0),
                "DEC_decimal": self.calibration_data.get("dec", 0),
                "RA_hms": self._format_calibration_data().get("Centro (RA)", ""),
                "DEC_dms": self._format_calibration_data().get("Centro (Dec)", ""),
                "Radio_grados": self.calibration_data.get("radius", 0),
                "Orientacion_grados": self.calibration_data.get("orientation", 0),
                "Escala_pixel_arcsec": self.calibration_data.get("pixscale", 0)
            }

            # Crear un DataFrame y guardarlo como CSV
            df = pd.DataFrame([data])
            
            # Si el archivo ya existe, agregar sin duplicar cabecera
            if os.path.exists(csv_path):
                existing_df = pd.read_csv(csv_path)
                df = pd.concat([existing_df, df], ignore_index=True)
            
            df.to_csv(csv_path, index=False)

            self._log(f"✅ Datos de calibración guardados en {csv_path}")
            return True

        except Exception as e:
            self._log(f"❌ Error al guardar datos de calibración en CSV: {e}")
            return False

    def process_fits_image(self, fits_file, output_dir=None):
        """
        Procesa una imagen FITS completa desde la carga hasta la descarga.
        """
        self._log(f"🚀 Iniciando procesamiento para {os.path.basename(fits_file)}")

        # Actualizar la imagen actual
        self.current_image = fits_file

        # Si no se proporciona un directorio específico, usar el predeterminado
        if output_dir is None:
            output_dir = self.output_directory
        
        if not output_dir:
            output_dir = os.path.dirname(fits_file)

        # Asegurar que la carpeta base exista
        os.makedirs(output_dir, exist_ok=True)

        # Ruta para el CSV
        csv_path = os.path.join(output_dir, "calibracion_astrometrica.csv")

        # Paso 1: Iniciar sesión
        if not self.login():
            return False

        # Paso 2: Subir archivo FITS
        if not self.upload_fits(fits_file):
            return False

        # Paso 3: Obtener Job ID
        if not self.get_job_id():
            return False

        # Paso 4: Esperar a que termine el procesamiento
        if not self.wait_for_job_completion():
            return False

        # Paso 5: Obtener datos de calibración
        if not self.get_calibration_data():
            return False

        # Guardar los datos de calibración
        self.save_calibration_to_csv(csv_path, os.path.basename(fits_file))

        # Paso 6: Descargar archivos resultantes
        return self.download_fits_files(output_dir)


# Clase auxiliar para manejo de API Key
class ApiKeyManager:
    """Gestiona la API key de Astrometry.net"""
    
    @staticmethod
    def get_storage_path() -> str:
        """Retorna la ruta donde se guarda la API key."""
        return os.path.join(os.path.expanduser("~"), ".astrometry_api_key")
    
    @staticmethod
    def save(api_key: str) -> bool:
        """Guarda la API key en un archivo seguro."""
        try:
            path = ApiKeyManager.get_storage_path()
            with open(path, 'w') as f:
                f.write(api_key.strip())
            try:
                os.chmod(path, 0o600)
            except:
                pass
            return True
        except Exception as e:
            print(f"Error guardando API key: {e}")
            return False
    
    @staticmethod
    def load() -> str:
        """Carga la API key desde el archivo."""
        try:
            path = ApiKeyManager.get_storage_path()
            if os.path.exists(path):
                with open(path, 'r') as f:
                    return f.read().strip()
        except Exception as e:
            print(f"Error cargando API key: {e}")
        return ""
    
    @staticmethod
    def mask(api_key: str) -> str:
        """Enmascara la API key para mostrar parcialmente."""
        if not api_key or len(api_key) < 8:
            return "***"
        return api_key[:4] + "*" * (len(api_key) - 8) + api_key[-4:]
    
    @staticmethod
    def is_valid(api_key: str) -> bool:
        """Valida que la API key tenga formato correcto."""
        if not api_key or len(api_key) < 10:
            return False
        return True