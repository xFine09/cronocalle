"""Copia de seguridad diaria de la base de datos SQLite. Solo stdlib.

Usa la API de copia de SQLite (`Connection.backup`), que da una copia coherente aunque
la aplicación esté escribiendo. Cada copia se llama `cronos-AAAA-MM-DD.sqlite3`, se
comprueba con `PRAGMA integrity_check` y se conservan las BACKUP_KEEP más recientes.

Uso:
    python copia_seguridad.py            # hace la copia de hoy (la rehace si ya existe) y sale
    python copia_seguridad.py --diario   # proceso que no termina: copia al arrancar si falta
                                         # la de hoy y después cada día a BACKUP_TIME (hora local)

Restaurar: parar la aplicación y copiar el fichero elegido encima de DATABASE_PATH.
"""

import argparse
import logging
import os
import re
import signal
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from datetime import time as Hora
from pathlib import Path

from config import Config

log = logging.getLogger("copia_seguridad")

_NOMBRE = re.compile(r"cronos-\d{4}-\d{2}-\d{2}\.sqlite3", re.ASCII)


class ErrorCopia(RuntimeError):
    pass


def nombre_copia(dia: date) -> str:
    return f"cronos-{dia.isoformat()}.sqlite3"


def hacer_copia(origen: Path, directorio: Path, dia: date) -> Path:
    """Copia `origen` a `directorio/cronos-<dia>.sqlite3` y la verifica. Devuelve la ruta."""
    if not origen.is_file():
        raise ErrorCopia(f"No existe la base de datos: {origen}")
    directorio.mkdir(parents=True, exist_ok=True)
    final = directorio / nombre_copia(dia)
    temporal = final.with_name(f".{final.name}.tmp")
    temporal.unlink(missing_ok=True)

    # La copia lleva datos personales: solo legible por el usuario que la hace.
    os.close(os.open(temporal, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600))
    try:
        fuente = sqlite3.connect(f"{origen.as_uri()}?mode=ro", uri=True)
        try:
            copia = sqlite3.connect(temporal)
            try:
                fuente.backup(copia)
                resultado = copia.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                copia.close()
        finally:
            fuente.close()
        if resultado != "ok":
            raise ErrorCopia(f"La copia no supera integrity_check: {resultado}")
        os.replace(temporal, final)  # atómico: nunca queda una copia a medias con el nombre bueno
    except BaseException:
        temporal.unlink(missing_ok=True)
        raise
    return final


def podar(directorio: Path, conservar: int) -> list[Path]:
    """Borra las copias más antiguas y deja las `conservar` más recientes. Devuelve las borradas."""
    copias = sorted(p for p in directorio.iterdir() if _NOMBRE.fullmatch(p.name))
    sobran = copias[: max(len(copias) - max(conservar, 1), 0)]
    for ruta in sobran:
        ruta.unlink(missing_ok=True)
    return sobran


def copiar_y_podar(dia: date) -> Path:
    ruta = hacer_copia(Config.DATABASE_PATH, Config.BACKUP_DIR, dia)
    borradas = podar(Config.BACKUP_DIR, Config.BACKUP_KEEP)
    log.info("Copia hecha: %s (%d antiguas borradas)", ruta, len(borradas))
    return ruta


def leer_hora(texto: str) -> Hora:
    try:
        return datetime.strptime(texto.strip(), "%H:%M").time()
    except ValueError:
        raise ErrorCopia(f"BACKUP_TIME debe ser HH:MM, no «{texto}».") from None


def proxima(ahora: datetime, hora: Hora) -> datetime:
    """Siguiente momento (estrictamente después de `ahora`) en que toca copia."""
    candidata = datetime.combine(ahora.date(), hora)
    return candidata if candidata > ahora else candidata + timedelta(days=1)


def bucle_diario(hora: Hora) -> None:
    if not (Config.BACKUP_DIR / nombre_copia(date.today())).exists():
        _intentar()
    while True:
        siguiente = proxima(datetime.now(), hora)
        log.info("Próxima copia: %s", siguiente.isoformat(sep=" ", timespec="minutes"))
        # Dormir a trozos aguanta cambios de hora y relojes que saltan.
        while (falta := (siguiente - datetime.now()).total_seconds()) > 0:
            time.sleep(min(falta, 3600))
        _intentar()


def _intentar() -> None:
    try:
        copiar_y_podar(date.today())
    except (ErrorCopia, OSError, sqlite3.Error):
        log.exception("La copia de seguridad ha fallado; se reintentará en la próxima vuelta.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Copia de seguridad de la base de datos.")
    parser.add_argument(
        "--diario", action="store_true", help="no termina: hace una copia al día a BACKUP_TIME"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.diario:
            # En Docker es el PID 1: sin esto, `docker stop` esperaría 10 s para matarlo.
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            bucle_diario(leer_hora(Config.BACKUP_TIME))
        else:
            copiar_y_podar(date.today())
    except (ErrorCopia, OSError, sqlite3.Error) as error:
        log.error("%s", error)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
