# Modelo de clasificación y seguimiento de estrellas variables para el cálculo de fotometría diferencial

**Autor:** Juan Carlos Bazán Panozo  
**Institución:** Universidad Mayor de San Andrés (UMSA)  
**Unidad académica:** Facultad de Ciencias Puras y Naturales  
**Programa:** Carrera de Informática, mención Ingeniería de Sistemas Informáticos  
**Tutor:** Ph.D. Moisés Martín Silva Choque  
**Lugar:** La Paz, Bolivia

## Resumen

Este proyecto presenta una aplicación de escritorio para apoyar el procesamiento de imágenes astronómicas en formato FITS y el cálculo de fotometría diferencial de estrellas variables. La interfaz, desarrollada con Flet y Fleting, coordina un flujo modular que comprende la clasificación de imágenes mediante XGBoost, la calibración astrométrica con Astrometry.net, el registro geométrico de los fotogramas y la asociación y seguimiento de fuentes estelares. A partir de esas etapas, el sistema calcula mediciones fotométricas y genera curvas de luz por sesión de observación. Los resultados y estados intermedios se organizan principalmente mediante archivos FITS y CSV. El repositorio incluye el código de la aplicación y cuadernos de Google Colab relacionados con los modelos de clasificación y seguimiento.

**Palabras clave:** imágenes astronómicas, FITS, XGBoost, seguimiento de fuentes, fotometría diferencial.

## Abstract

This project presents a desktop application designed to support the processing of astronomical images in FITS format and the differential photometry of variable stars. Its graphical interface, developed with Flet and Fleting, coordinates a modular workflow that includes image classification with XGBoost, astrometric calibration through Astrometry.net, geometric registration of frames, and the association and tracking of stellar sources. Based on these steps, the system calculates photometric measurements and generates light curves for each observing session. Intermediate and final results are organized mainly as FITS and CSV files. The repository contains the application source code and Google Colab notebooks related to the classification and tracking models.

**Keywords:** astronomical images, FITS, XGBoost, source tracking, differential photometry.

## Descripción

La aplicación integra etapas de procesamiento de imágenes astronómicas y presenta sus operaciones mediante una interfaz gráfica construida con Flet y Fleting. El proyecto está organizado en componentes para vistas, controladores, servicios, modelos, configuración y utilidades centrales.

## Funcionalidades

- Clasificación de imágenes FITS en las categorías buenas, borrosas y sin estrellas mediante un modelo XGBoost.
- Revisión y validación de las imágenes clasificadas.
- Calibración astrométrica mediante el servicio Astrometry.net.
- Selección y seguimiento de la estrella variable y de las estrellas de comparación.
- Cálculo de fotometría diferencial y generación de curvas de luz.
- Visualización y exportación de resultados en archivos CSV y FITS.

## Arquitectura y manejo de datos

La interfaz se organiza en vistas, controladores y servicios. Las vistas presentan las pantallas y reciben las acciones del usuario; los controladores coordinan esas acciones; y los servicios ejecutan las operaciones de clasificación, calibración, seguimiento y fotometría. Los módulos centrales administran el enrutamiento, el estado de la aplicación, los registros y el manejo de errores.

Las imágenes FITS y los archivos CSV funcionan como entradas y salidas entre las etapas. Entre los resultados generados se encuentran informes de clasificación, archivos de calibración astrométrica, registros de seguimiento y mediciones fotométricas.

El proyecto contiene una conexión configurada por defecto para SQLite, con la ruta `Tesis/data/fleting.db`. Los resultados FITS y CSV del flujo se conservan como archivos. El soporte MySQL presente en la configuración todavía requiere implementación.

## Organización del proyecto

```text
TesisMejorado/
├── Modelos_colab/          # Cuadernos de clasificación y seguimiento
├── Tesis/
│   ├── controllers/        # Coordinación de acciones de la interfaz
│   ├── core/               # Enrutamiento, estado, registros y errores
│   ├── models/             # Modelos de datos y estado de vistas
│   ├── services/           # Clasificación, astrometría y fotometría
│   ├── views/              # Vistas y componentes gráficos
│   ├── configs/             # Rutas, temas, idioma y almacenamiento
│   ├── modelIA/             # Modelo XGBoost usado por la clasificación
│   └── main.py              # Punto de entrada de la aplicación
├── requirements.txt        # Dependencias del proyecto
├── .env.example            # Plantilla de configuración de Astrometry.net
└── bridge.py               # Función auxiliar de asociación fotométrica
```

## Requisitos

- Windows.
- Python 3.14, versión disponible en el entorno de desarrollo actual.
- Dependencias indicadas en `requirements.txt`.
- Conexión a Internet y una clave de Astrometry.net para utilizar la calibración astrométrica en línea.

El entorno de desarrollo actual registra Flet 0.81.0 y Fleting 1.1.34.

## Instalación en Windows

Abre PowerShell en la carpeta del repositorio y crea un entorno virtual:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

El código importa `astroalign` y `sep`, pero ambos paquetes no figuran actualmente en `requirements.txt`. Instálalos también para habilitar el flujo de seguimiento:

```powershell
python -m pip install astroalign==2.6.2 sep==1.4.1
```

Copia la plantilla de la clave a la ubicación desde donde la aplicación la carga:

```powershell
Copy-Item .env.example .\Tesis\.env
notepad .\Tesis\.env
```

En `Tesis\.env`, reemplaza el valor de ejemplo por tu clave de Astrometry.net:

```dotenv
ASTROMETRY_API_KEY=tu_clave_aqui
```

No publiques ni compartas el archivo `.env`. La clave se requiere para la calibración astrométrica en línea.

## Ejecución

Con el entorno virtual activado, inicia la aplicación desde el directorio `Tesis`:

```powershell
Set-Location .\Tesis
python .\main.py
```

La clasificación requiere el archivo `Tesis/modelIA/modelo_xgboost.pkl`. Asegúrate de que esté disponible en esa ruta.

## Cuadernos de Google Colab

Los cuadernos relacionados con la clasificación y el seguimiento se encuentran en `Modelos_colab/`. Antes de ejecutarlos, revisa las rutas de entrada y salida y adáptalas al Google Drive de la sesión. Las imágenes FITS y otros datos observacionales no forman parte del repositorio.

## Archivos que no deben publicarse

Antes de subir el proyecto a un repositorio público, confirma que no se incluyan:

- El archivo `.env`, claves de API ni otros secretos.
- Entornos virtuales como `venv/` o `.venv/`.
- Imágenes FITS, catálogos o datos observacionales que no se hayan autorizado para su distribución.
- CSV de resultados, bases de datos locales, registros y archivos generados durante la ejecución.

Revisa el `.gitignore` y añade patrones para excluir directorios locales de datos, resultados, registros y la base SQLite si todavía no están cubiertos.

## Cita académica

Al reutilizar el código, cita la tesis y la versión del repositorio consultada. Para facilitar la identificación de la versión, se recomienda crear una etiqueta de Git para cada publicación estable y conservar el identificador del commit correspondiente.
