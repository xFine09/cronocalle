import sqlite3
from pathlib import Path

from flask import Flask, current_app, g


def conectar(ruta: Path | str) -> sqlite3.Connection:
    """Abre una conexión con claves foráneas activas y filas accesibles por nombre."""
    conexion = sqlite3.connect(ruta)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def get_db() -> sqlite3.Connection:
    """Conexión de la petición actual (una por petición)."""
    if "db" not in g:
        g.db = conectar(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_error=None) -> None:
    conexion = g.pop("db", None)
    if conexion is not None:
        conexion.close()


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)
