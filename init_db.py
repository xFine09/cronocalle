"""Crea la base de datos SQLite a partir de app/schema.sql y carga los municipios.

Uso:
    python init_db.py                # crea la base y carga los municipios; falla si ya existe
    python init_db.py --force        # borra la base existente y la recrea (se pierden los datos)
    python init_db.py --municipios   # añade a una base existente los municipios que falten
    python init_db.py --actualizar   # crea la base si falta; si existe, añade las tablas nuevas
"""

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from config import RAIZ, Config

ESQUEMA = RAIZ / "app" / "schema.sql"
MUNICIPIOS = RAIZ / "app" / "datos" / "municipios_cadiz.csv"


def crear_base(ruta: Path) -> None:
    """Crea las tablas que falten (en una base nueva, todas)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta)
    try:
        conexion.executescript(ESQUEMA.read_text(encoding="utf-8"))
    finally:
        conexion.close()


def cargar_municipios(ruta: Path, origen: Path = MUNICIPIOS) -> int:
    """Inserta los municipios del CSV que falten, sin modificar los existentes.

    Devuelve cuántos se han añadido.
    """
    with origen.open(encoding="utf-8-sig", newline="") as fichero:
        filas = [
            (f["nombre"], float(f["lat"]), float(f["lon"])) for f in csv.DictReader(fichero)
        ]
    conexion = sqlite3.connect(ruta)
    try:
        with conexion:
            cursor = conexion.executemany(
                "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?) "
                "ON CONFLICT (nombre) DO NOTHING",
                filas,
            )
        return cursor.rowcount
    finally:
        conexion.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Crea la base de datos.")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument(
        "--force",
        action="store_true",
        help="borra la base de datos existente y la recrea (se pierden los datos)",
    )
    grupo.add_argument(
        "--municipios",
        action="store_true",
        help="añade los municipios que falten a una base existente, sin borrar nada",
    )
    grupo.add_argument(
        "--actualizar",
        action="store_true",
        help="crea la base si no existe; si existe, le añade las tablas nuevas sin tocar los datos",
    )
    args = parser.parse_args()

    ruta = Config.DATABASE_PATH
    if args.actualizar and ruta.exists():
        crear_base(ruta)  # el esquema es todo IF NOT EXISTS
        print(f"Esquema al día: {ruta}")
        return 0
    if args.municipios:
        if not ruta.exists():
            print(f"No existe la base de datos: {ruta}", file=sys.stderr)
            return 1
    else:
        if ruta.exists():
            if not args.force:
                print(f"La base de datos ya existe: {ruta}", file=sys.stderr)
                print("Usa --force para borrarla y recrearla.", file=sys.stderr)
                return 1
            ruta.unlink()
        crear_base(ruta)
        Config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Base de datos creada: {ruta}")

    print(f"Municipios añadidos: {cargar_municipios(ruta)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
