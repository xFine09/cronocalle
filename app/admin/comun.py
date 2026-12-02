"""Piezas compartidas por los CRUD del administrador."""

import sqlite3

from flask import abort, flash, redirect, render_template, request, url_for

from ..db import get_db
from ..geo import haversine
from ..texto import normalizar


def obtener_o_404(sql: str, id_: int) -> sqlite3.Row:
    try:
        fila = get_db().execute(sql, (id_,)).fetchone()
    except OverflowError:  # id de la URL mayor que un INTEGER de SQLite
        fila = None
    if fila is None:
        abort(404)
    return fila


def turnos_de(db: sqlite3.Connection, competicion_id: int) -> list[sqlite3.Row]:
    """Turnos de una competición en orden cronológico."""
    return db.execute(
        "SELECT id, fecha, momento FROM turnos WHERE competicion_id = ? ORDER BY fecha, momento",
        (competicion_id,),
    ).fetchall()


def cronos_con_distancia(db: sqlite3.Connection, sede) -> list[dict]:
    """Todos los cronos con su distancia (`km`) a la sede, de más cerca a más lejos."""
    filas = db.execute(
        """SELECT c.id, c.nombre, c.activo, m.nombre AS municipio, m.lat, m.lon
             FROM cronos c
             JOIN municipios m ON m.id = c.municipio_id"""
    ).fetchall()
    cronos = [
        {**dict(f), "km": haversine(f["lat"], f["lon"], sede["lat"], sede["lon"])}
        for f in filas
    ]
    cronos.sort(key=lambda c: (c["km"], normalizar(c["nombre"])))
    return cronos


def nombre_repetido(filas, nombre: str, id_propio: int | None) -> bool:
    """¿Hay otra fila (id, nombre) con el mismo nombre ignorando mayúsculas y tildes?"""
    buscado = normalizar(nombre)
    return any(f["id"] != id_propio and normalizar(f["nombre"]) == buscado for f in filas)


def borrar_con_confirmacion(
    *, id_: int, sql: str, titulo: str, volver: str, en_uso: str, aviso: str | None = None
):
    """GET muestra la confirmación; POST borra, salvo que la fila esté en uso."""
    destino = url_for(volver)
    if request.method == "POST":
        db = get_db()
        try:
            with db:
                db.execute(sql, (id_,))
        except sqlite3.IntegrityError:
            flash(en_uso, "error")
        else:
            flash("Borrado correctamente.", "exito")
        return redirect(destino)
    return render_template(
        "admin/confirmar_borrado.html", titulo=titulo, aviso=aviso, volver=destino
    )
