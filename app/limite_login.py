"""Límite de intentos de login por dirección IP. Sin dependencias de Flask.

Los intentos se guardan en la tabla `intentos_login` (y no en memoria) para que el
límite valga igual con varios procesos de gunicorn. Cada intento se anota *antes* de
comprobar la contraseña, dentro de una transacción, así que varias peticiones a la vez
no pueden colarse por encima del límite; un login correcto borra los de esa IP.
"""

import ipaddress
import math
import sqlite3

MAX_INTENTOS = 5
VENTANA = 15 * 60  # segundos


def clave(ip: str | None) -> str:
    """IP con la que se cuentan los intentos. En IPv6, el /64: cada cliente suele tener uno entero."""
    try:
        direccion = ipaddress.ip_address(ip or "")
    except ValueError:
        return "desconocida"
    if isinstance(direccion, ipaddress.IPv6Address):
        if direccion.ipv4_mapped:
            return str(direccion.ipv4_mapped)
        return str(ipaddress.ip_network(f"{direccion}/64", strict=False))
    return str(direccion)


def reservar_intento(db: sqlite3.Connection, ip: str, ahora: float) -> int:
    """Anota un intento y devuelve 0, o los segundos que faltan si la IP está bloqueada.

    Si está bloqueada no se anota nada (no se alarga el bloqueo).
    """
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM intentos_login WHERE momento <= ?", (ahora - VENTANA,))
        recientes = [
            fila[0]
            for fila in db.execute(
                "SELECT momento FROM intentos_login WHERE ip = ? ORDER BY momento DESC LIMIT ?",
                (ip, MAX_INTENTOS),
            )
        ]
        if len(recientes) >= MAX_INTENTOS:
            # Se desbloquea cuando el más antiguo de los últimos MAX_INTENTOS sale de la ventana.
            return max(1, math.ceil(recientes[-1] + VENTANA - ahora))
        db.execute("INSERT INTO intentos_login (ip, momento) VALUES (?, ?)", (ip, ahora))
    return 0


def olvidar(db: sqlite3.Connection, ip: str) -> None:
    """Tras un login correcto, la IP empieza de cero."""
    with db:
        db.execute("DELETE FROM intentos_login WHERE ip = ?", (ip,))
