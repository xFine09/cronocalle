"""Configuración leída de variables de entorno.

No importa Flask para que `init_db.py` funcione solo con la stdlib.
"""

import os
from datetime import timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

SECRET_KEY_DESARROLLO = "solo-para-desarrollo-cambiame"


def _ruta(variable: str, por_defecto: Path) -> Path:
    """Lee una ruta del entorno; si es relativa, la resuelve desde la raíz del proyecto."""
    valor = os.environ.get(variable)
    ruta = Path(valor) if valor else por_defecto
    return ruta if ruta.is_absolute() else RAIZ / ruta


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", SECRET_KEY_DESARROLLO)
    DATABASE_PATH = _ruta("DATABASE_PATH", RAIZ / "instance" / "cronos.sqlite3")
    UPLOAD_DIR = _ruta("UPLOAD_DIR", RAIZ / "instance" / "importaciones")
    # Hash generado con werkzeug.security.generate_password_hash.
    # Vacío = login de administrador desactivado.
    ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
    BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000").rstrip("/")
    # Cookie de sesión: no viaja en peticiones POST de otros sitios y, con HTTPS, solo cifrada.
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = BASE_URL.startswith("https://")
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # límite de subida: 5 MB
