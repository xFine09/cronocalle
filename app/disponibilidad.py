"""Lectura y escritura de la disponibilidad. Sin dependencias de Flask.

`disponible` es 1 (sí) o 0 (no); sin fila el crono no ha respondido. Aquí, `None`
significa «sin respuesta»: guardarlo borra la fila.
"""

import sqlite3
from collections.abc import Iterable

Cambio = tuple[int, int, int | None]  # (crono_id, turno_id, disponible)


def guardar(db: sqlite3.Connection, cambios: Iterable[Cambio]) -> int:
    """Aplica los cambios dentro de la transacción abierta; devuelve cuántos recibió."""
    n = 0
    for crono_id, turno_id, disponible in cambios:
        n += 1
        if disponible is None:
            db.execute(
                "DELETE FROM disponibilidad WHERE crono_id = ? AND turno_id = ?",
                (crono_id, turno_id),
            )
        else:
            db.execute(
                """INSERT INTO disponibilidad (crono_id, turno_id, disponible)
                   VALUES (?, ?, ?)
                   ON CONFLICT (crono_id, turno_id) DO UPDATE SET disponible = excluded.disponible""",
                (crono_id, turno_id, disponible),
            )
    return n
