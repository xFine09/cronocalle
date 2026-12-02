"""Matriz crono × turno de una competición, editable por el administrador."""

from flask import flash, redirect, render_template, request, url_for

from .. import disponibilidad
from ..db import get_db
from ..validacion import MOMENTOS, codificar_fila, validar_matriz
from . import bp
from .comun import cronos_con_distancia, obtener_o_404, turnos_de


@bp.route("/competiciones/<int:id_>/disponibilidad", methods=["GET", "POST"])
def competicion_disponibilidad(id_):
    db = get_db()
    competicion = obtener_o_404(
        """SELECT c.id, c.nombre, s.nombre AS sede, s.calles, s.lat, s.lon
             FROM competiciones c
             JOIN sedes s ON s.id = c.sede_id
            WHERE c.id = ?""",
        id_,
    )
    destino = url_for("admin.competicion_disponibilidad", id_=id_)
    turnos = turnos_de(db, id_)
    turnos_ids = [t["id"] for t in turnos]

    if request.method == "POST":
        with db:
            # Bloquea la escritura desde ya: los turnos que se comprueban no cambian antes de guardar.
            db.execute("BEGIN IMMEDIATE")
            vigentes = [t["id"] for t in turnos_de(db, id_)]
            cronos_ids = [f["id"] for f in db.execute("SELECT id FROM cronos")]
            cambios, errores = validar_matriz(request.form, cronos_ids, vigentes)
            if not errores:
                disponibilidad.guardar(db, cambios)
        if errores:
            for mensaje in errores.values():
                flash(mensaje, "error")
        elif cambios:
            n = len(cambios)
            flash(f"Disponibilidad guardada: {n} {'cambio' if n == 1 else 'cambios'}.", "exito")
        else:
            flash("No había cambios que guardar.", "exito")
        return redirect(destino)

    respuestas = {
        (f["crono_id"], f["turno_id"]): f["disponible"]
        for f in db.execute(
            """SELECT d.crono_id, d.turno_id, d.disponible
                 FROM disponibilidad d
                 JOIN turnos t ON t.id = d.turno_id
                WHERE t.competicion_id = ?""",
            (id_,),
        )
    }
    cronos = cronos_con_distancia(db, competicion)
    for c in cronos:
        c["valores"] = [respuestas.get((c["id"], t)) for t in turnos_ids]
        c["original"] = codificar_fila(c["valores"])
    # Solo los activos entran en la asignación automática, así que son los que cuentan.
    disponibles = [
        sum(1 for c in cronos if c["activo"] and c["valores"][i] == 1)
        for i in range(len(turnos))
    ]
    dias = {}
    for t in turnos:
        dias[t["fecha"]] = dias.get(t["fecha"], 0) + 1
    return render_template(
        "admin/competiciones/disponibilidad.html",
        competicion=competicion,
        turnos=turnos,
        dias=dias,
        cronos=cronos,
        disponibles=disponibles,
        momentos=MOMENTOS,
        turnos_ids=",".join(map(str, turnos_ids)),
    )
