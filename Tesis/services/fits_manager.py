import os
import csv
from typing import Dict, List, Tuple, Any, Optional
from astropy.io import fits
from astropy.wcs import WCS
import numpy as np


class FitsManager:
    def __init__(self):
        self.folder_path = ""
        self.csv_data = None
        self.header_data = None
        self.first_good_image_path = None
        self.campos_interes = []  # Campos principales a mostrar
        self._restricted_fields = [
            'SIMPLE', 'BITPIX', 'NAXIS', 'NAXIS1', 'NAXIS2',
            'EXTEND', 'BSCALE', 'BZERO', 'DATE', 'DATE-OBS',
            'INSTRUME', 'TELESCOP', 'OBSERVER'
        ]  # Campos que no se pueden modificar/eliminar

    def set_folder_path(self, path: str):
        """Establece la carpeta de trabajo."""
        self.folder_path = path

    def load_csv_results(self) -> Tuple[bool, str]:
        """
        Carga el archivo CSV con los resultados de calibración.
        Busca en la carpeta de resultados_fits dentro del directorio seleccionado.
        """
        if not self.folder_path:
            return False, "No hay carpeta seleccionada"

        # Verificar que la carpeta existe
        if not os.path.exists(self.folder_path):
            return False, f"La carpeta no existe: {self.folder_path}"

        # Definir la carpeta de resultados
        resultados_folder = os.path.join(self.folder_path, "resultados_fits")
        
        # Si no existe la carpeta resultados_fits, buscar en la raíz
        search_folder = resultados_folder if os.path.exists(resultados_folder) else self.folder_path
        
        print(f"Buscando CSV en: {search_folder}")  # Debug
        
        # Buscar archivos CSV en la carpeta (insensible a mayúsculas)
        csv_files = []
        for f in os.listdir(search_folder):
            if f.lower().endswith('.csv'):
                csv_files.append(f)
        
        if not csv_files:
            # Listar archivos disponibles para debug
            all_files = os.listdir(search_folder)
            files_info = ", ".join(all_files[:10])  # Mostrar primeros 10
            return False, f"No se encontró archivo CSV en:\n{search_folder}\nArchivos encontrados: {files_info}"
        
        # Tomar el primer CSV encontrado
        csv_path = os.path.join(search_folder, csv_files[0])
        
        try:
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                self.csv_data = list(reader)
            
            if not self.csv_data:
                return False, f"El archivo CSV está vacío: {csv_files[0]}"
            
            # Identificar la primera imagen "buena"
            self._find_first_good_image()
            
            return True, f"CSV cargado: {csv_files[0]} ({(len(self.csv_data))} registros)"
        
        except Exception as e:
            return False, f"Error al cargar CSV: {str(e)}"

    def _find_first_good_image(self):
        """
        Encuentra la primera imagen con calidad aceptable.
        Busca en la carpeta de imágenes (raíz del proyecto) no en resultados_fits.
        """
        if not self.csv_data:
            return
        
        # Buscar columna de nombre de archivo
        file_col = None
        for col in self.csv_data[0].keys():
            if col.upper() in ['FILE', 'FILENAME', 'IMAGE', 'ARCHIVO']:
                file_col = col
                break
        
        if not file_col:
            # Si no hay columna de archivo, tomar el primero
            if self.csv_data:
                first_file = self.csv_data[0].get(list(self.csv_data[0].keys())[0])
                # Buscar en la carpeta raíz (no en resultados_fits)
                self.first_good_image_path = os.path.join(
                    self.folder_path, first_file
                )
            return
        
        # Buscar columna de calidad
        quality_col = None
        for col in self.csv_data[0].keys():
            if col.upper() in ['QUALITY', 'Q', 'CALIDAD', 'FLAG']:
                quality_col = col
                break
        
        # Encontrar primera imagen con buena calidad
        for row in self.csv_data:
            file_name = row.get(file_col, '')
            if not file_name:
                continue
            
            # Verificar calidad si existe columna
            if quality_col:
                quality = row.get(quality_col, '')
                # Ajusta según tus criterios de calidad
                if str(quality).strip().lower() in ['', 'good', 'ok', '1', 'true', 'buena']:
                    # Buscar en la carpeta raíz (no en resultados_fits)
                    self.first_good_image_path = os.path.join(
                        self.folder_path, file_name
                    )
                    print(f"Imagen encontrada: {self.first_good_image_path}")  # Debug
                    return
            else:
                # Sin columna de calidad, tomar la primera
                self.first_good_image_path = os.path.join(
                    self.folder_path, file_name
                )
                return
            
    def load_fits_header(self) -> Tuple[bool, Any]:
        """Carga el header FITS de la primera imagen buena."""
        # Si no hay imagen seleccionada, buscar cualquier FITS en la carpeta raíz
        if not self.first_good_image_path:
            # Buscar archivos FITS en la carpeta raíz
            fits_files = []
            for f in os.listdir(self.folder_path):
                if f.lower().endswith(('.fits', '.fit')):
                    fits_files.append(f)
            
            if not fits_files:
                return False, f"No se encontraron archivos FITS en {self.folder_path}"
            
            self.first_good_image_path = os.path.join(self.folder_path, fits_files[0])
            print(f"Usando archivo FITS por defecto: {self.first_good_image_path}")
        
        if not os.path.exists(self.first_good_image_path):
            return False, f"El archivo no existe: {self.first_good_image_path}"
        
        try:
            with fits.open(self.first_good_image_path) as hdul:
                header = hdul[0].header
                self.header_data = header
                self._extract_campos_interes()
                return True, header
        except Exception as e:
            return False, f"Error al leer FITS: {str(e)}"

    def _extract_campos_interes(self):
        """Extrae campos de interés del header FITS."""
        if not self.header_data:
            return
        
        # Campos típicos de interés en astronomía
        campos_comunes = [
            'OBJECT', 'RA', 'DEC', 'EXPTIME', 'FILTER', 'AIRMASS',
            'JD', 'JD-OBS', 'MJD-OBS', 'DATE-OBS', 'IMAGETYP',
            'INSTRUME', 'TELESCOP', 'CCD-TEMP', 'FOCUS', 'GAIN',
            'OFFSET', 'BINNING', 'CRPIX1', 'CRPIX2', 'CRVAL1', 'CRVAL2',
            'CD1_1', 'CD1_2', 'CD2_1', 'CD2_2', 'CTYPE1', 'CTYPE2'
        ]
        
        # Solo incluir campos que existen en el header
        self.campos_interes = [
            campo for campo in campos_comunes 
            if campo in self.header_data
        ]
        
        # Si no hay campos de interés, mostrar algunos primeros
        if not self.campos_interes and self.header_data:
            # Tomar primeros 15 campos como interés
            self.campos_interes = list(self.header_data.keys())[:15]

    def get_restricted_fields(self) -> List[str]:
        """Retorna la lista de campos que no se pueden modificar."""
        return self._restricted_fields.copy()

    def save_header_changes(self, edited: Dict[str, Dict]) -> Tuple[bool, str]:
        """
        Guarda los cambios en el header FITS.
        edited: dict con formato {key: {'value': new_value, 'comment': new_comment}}
        """
        if not self.first_good_image_path:
            return False, "No hay archivo FITS cargado"
        
        if not edited:
            return False, "No hay cambios para guardar"
        
        try:
            # Crear backup antes de modificar
            backup_path = self.first_good_image_path + '.backup'
            if not os.path.exists(backup_path):
                import shutil
                shutil.copy2(self.first_good_image_path, backup_path)
            
            # Modificar el archivo FITS
            with fits.open(self.first_good_image_path, mode='update') as hdul:
                header = hdul[0].header
                
                for key, changes in edited.items():
                    if key in self._restricted_fields:
                        continue  # Saltar campos restringidos
                    
                    if 'value' in changes and changes['value']:
                        # Convertir valor al tipo apropiado
                        new_value = self._convert_value(changes['value'])
                        header[key] = new_value
                    
                    if 'comment' in changes and changes['comment']:
                        header.comments[key] = changes['comment']
                
                hdul.flush()
            
            # Recargar header
            self.load_fits_header()
            return True, "Cambios guardados exitosamente"
        
        except Exception as e:
            return False, f"Error al guardar cambios: {str(e)}"

    def _convert_value(self, value: str):
        """Convierte string al tipo apropiado (int, float, str)."""
        value = value.strip()
        
        # Intentar convertir a entero
        try:
            return int(value)
        except ValueError:
            pass
        
        # Intentar convertir a float
        try:
            return float(value)
        except ValueError:
            pass
        
        # Mantener como string
        return value

    def add_new_field(self, key: str, value: str, comment: str = "") -> Tuple[bool, str]:
        """Agrega un nuevo campo al header FITS."""
        if not self.first_good_image_path:
            return False, "No hay archivo FITS cargado"
        
        if not key:
            return False, "El nombre del campo no puede estar vacío"
        
        if key in self._restricted_fields:
            return False, f"El campo '{key}' es restringido y no puede ser agregado"
        
        try:
            with fits.open(self.first_good_image_path, mode='update') as hdul:
                header = hdul[0].header
                
                if key in header:
                    return False, f"El campo '{key}' ya existe. Use editar para modificarlo."
                
                new_value = self._convert_value(value)
                header[key] = (new_value, comment if comment else f"Campo agregado por usuario")
                hdul.flush()
            
            # Recargar header
            self.load_fits_header()
            
            # Actualizar campos de interés si es relevante
            if key not in self.campos_interes and len(self.campos_interes) < 30:
                self.campos_interes.append(key)
            
            return True, f"Campo '{key}' agregado exitosamente"
        
        except Exception as e:
            return False, f"Error al agregar campo: {str(e)}"

    def delete_field(self, key: str) -> Tuple[bool, str]:
        """Elimina un campo del header FITS."""
        if not self.first_good_image_path:
            return False, "No hay archivo FITS cargado"
        
        if key in self._restricted_fields:
            return False, f"El campo '{key}' es restringido y no puede ser eliminado"
        
        try:
            with fits.open(self.first_good_image_path, mode='update') as hdul:
                header = hdul[0].header
                
                if key not in header:
                    return False, f"El campo '{key}' no existe en el header"
                
                # Eliminar el campo
                del header[key]
                hdul.flush()
            
            # Recargar header
            self.load_fits_header()
            
            # Eliminar de campos de interés si existe
            if key in self.campos_interes:
                self.campos_interes.remove(key)
            
            return True, f"Campo '{key}' eliminado exitosamente"
        
        except Exception as e:
            return False, f"Error al eliminar campo: {str(e)}"

    def recargar_header(self) -> Tuple[bool, Any]:
        """Recarga el header FITS desde el archivo."""
        return self.load_fits_header()

    def get_wcs(self) -> Optional[WCS]:
        """Obtiene el objeto WCS del header para astrometría."""
        if not self.header_data:
            return None
        
        try:
            wcs = WCS(self.header_data)
            return wcs if wcs.is_celestial else None
        except Exception:
            return None

    def cleanup(self):
        """Limpia recursos temporales."""
        # Aquí puedes agregar limpieza de archivos temporales si es necesario
        pass

    def get_image_data(self) -> Optional[np.ndarray]:
        """Obtiene los datos de la imagen FITS."""
        if not self.first_good_image_path:
            return None
        
        try:
            with fits.open(self.first_good_image_path) as hdul:
                return hdul[0].data
        except Exception:
            return None