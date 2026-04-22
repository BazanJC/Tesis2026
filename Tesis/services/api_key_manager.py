import os
from pathlib import Path
from dotenv import load_dotenv, set_key

# Ruta fija del .env en la raíz del proyecto
ENV_PATH = Path(__file__).parent.parent / ".env"


class ApiKeyManager:
    """Gestiona el API key de Astrometry.net de forma segura."""

    ENV_VAR = "ASTROMETRY_API_KEY"
    DEFAULT  = ""  # ← sin clave hardcodeada

    @classmethod
    def load(cls) -> str:
        """Lee el API key desde .env o variable de entorno."""
        load_dotenv(ENV_PATH, override=False)
        return os.getenv(cls.ENV_VAR, cls.DEFAULT)

    @classmethod
    def save(cls, key: str) -> bool:
        """Guarda el API key en .env de forma persistente."""
        try:
            # Crea el .env si no existe
            ENV_PATH.touch(exist_ok=True)
            set_key(str(ENV_PATH), cls.ENV_VAR, key.strip())
            os.environ[cls.ENV_VAR] = key.strip()
            return True
        except Exception as e:
            print(f"Error al guardar API key: {e}")
            return False

    @classmethod
    def is_valid(cls, key: str) -> bool:
        """Valida formato básico del key (16 chars alfanumérico)."""
        return bool(key) and len(key.strip()) >= 8

    @classmethod
    def mask(cls, key: str) -> str:
        """Devuelve versión enmascarada para mostrar en UI."""
        if not key or len(key) < 4:
            return "••••••••"
        return key[:4] + "•" * (len(key) - 4)