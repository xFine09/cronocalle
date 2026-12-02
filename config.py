"""Configuración leída de variables de entorno.

No importa Flask para que `init_db.py` y `copia_seguridad.py` funcionen solo con la stdlib.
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


def _entero(variable: str, por_defecto: int) -> int:
    valor = os.environ.get(variable, "").strip()
    if not valor:
        return por_defecto
    try:
        return int(valor)
    except ValueError:
        raise SystemExit(f"La variable de entorno {variable} debe ser un número entero.") from None


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", SECRET_KEY_DESARROLLO)
    DATABASE_PATH = _ruta("DATABASE_PATH", RAIZ / "instance" / "cronos.sqlite3")
    UPLOAD_DIR = _ruta("UPLOAD_DIR", RAIZ / "instance" / "importaciones")
    # Hash generado con werkzeug.security.generate_password_hash.
    # Vacío = login de administrador desactivado.
    ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "").strip()
    BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000").rstrip("/")
    # Nº de proxies inversos delante de la app (nginx, Caddy...). Con 0 se ignoran las
    # cabeceras X-Forwarded-*; con 1 o más, se usan para la IP del cliente y el esquema.
    TRUSTED_PROXIES = _entero("TRUSTED_PROXIES", 0)

    # Cookie de sesión: no viaja en peticiones POST de otros sitios, JavaScript no la lee
    # y, con HTTPS, solo va cifrada y con el prefijo __Host- (sin Domain, Path=/).
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = BASE_URL.startswith("https://")
    SESSION_COOKIE_NAME = "__Host-sesion" if SESSION_COOKIE_SECURE else "sesion"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # límite de subida: 5 MB
    # La matriz de disponibilidad envía un campo por crono y turno; el tope real del
    # tamaño lo pone MAX_CONTENT_LENGTH (el valor por defecto de Flask, 1000, se queda corto).
    MAX_FORM_PARTS = 50_000

    # Copias de seguridad (copia_seguridad.py)
    BACKUP_DIR = _ruta("BACKUP_DIR", RAIZ / "instance" / "copias")
    BACKUP_KEEP = _entero("BACKUP_KEEP", 30)  # nº de copias diarias que se conservan
    BACKUP_TIME = os.environ.get("BACKUP_TIME", "03:30")  # hora local, con --diario
