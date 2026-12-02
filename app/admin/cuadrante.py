"""Cuadrante calle × turno de una competición: asignación automática y edición a mano."""

from flask import flash, redirect, render_template, request, url_for

from .. import asignacion
from ..db import get_db
from ..formato import fecha_con_dia
from ..validacion import MOMENTOS, validar_cuadrante
from . import bp
from .comun import cronos_con_distancia, obtener_o_404, turnos_de

SQL_COMPETICION = """SELECT c.id, c.nombre, c.publicada, s.nombre AS sede, s.calles, s.lat, s.lon
                       FROM competiciones c
                       JOIN sedes s ON s.id = c.sede_id
                      WHERE c.id = ?"""


def _etiquetas(turnos) -> dict[int, str]:
    return {t["id"]: f"{fecha_con_dia(t['fecha'])}, {MOMENTOS[t['momento']].lower()}" for t in turnos}


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


@bp.route("/competiciones/<int:id_>/cuadrante", methods=["GET", "POST"])
def competicion_cuadrante(id_):
    db = get_db()
    competicion = obtener_o_404(SQL_COMPETICION, id_)
    destino = url_for("admin.competicion_cuadrante", id_=id_)

    if request.method == "POST":
        with db:
            # Bloquea la escritura: lo que se compara no cambia antes de guardar.
            db.execute("BEGIN IMMEDIATE")
            vigente = db.execute(SQL_COMPETICION, (id_,)).fetchone()
            turnos = turnos_de(db, id_)
            cronos = {f["id"]: f["nombre"] for f in db.execute("SELECT id, nombre FROM cronos")}
            cambios, errores, enviado = validar_cuadrante(
                request.form,
                [t["id"] for t in turnos],
                vigente["calles"],
                cronos,
                asignacion.leer_cuadrante(db, id_),
                _etiquetas(turnos),
            )
            if not errores:
                asignacion.guardar_turnos(db, cambios)
        if errores and all(k.startswith("repetido_") for k in errores):
            # Error que el admin corrige en el mismo formulario: no perder lo que ha puesto.
            originales = {t["id"]: request.form.get(f"orig_{t['id']}", "") for t in turnos}
            return _mostrar(db, competicion, enviado, originales, errores)
        if errores:
            for mensaje in dict.fromkeys(errores.values()):
                flash(mensaje, "error")
        elif cambios:
            flash(f"Cuadrante guardado: {_plural(len(cambios), 'turno cambiado', 'turnos cambiados')}.", "exito")
        else:
            flash("No había cambios que guardar.", "exito")
        return redirect(destino)

    return _mostrar(db, competicion, asignacion.leer_cuadrante(db, id_))


@bp.route("/competiciones/<int:id_>/cuadrante/automatica", methods=["POST"])
def competicion_asignacion_automatica(id_):
    obtener_o_404("SELECT id FROM competiciones WHERE id = ?", id_)
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        propuesta = asignacion.proponer_asignacion(db, id_)
        asignacion.aplicar(db, propuesta)
    vacias = propuesta.calles_vacias
    if vacias:
        flash(
            "Asignación automática hecha. Faltan cronos: "
            f"{_plural(vacias, 'calle queda vacía', 'calles quedan vacías')}.",
            "error",
        )
    else:
        flash("Asignación automática hecha: todas las calles cubiertas.", "exito")
    return redirect(url_for("admin.competicion_cuadrante", id_=id_))


def _mostrar(db, competicion, cuadrante, originales=None, errores=None):
    calles = competicion["calles"]
    turnos = turnos_de(db, competicion["id"])
    if originales is None:
        originales = {
            t["id"]: asignacion.codificar_turno(cuadrante.get(t["id"], {}), calles) for t in turnos
        }
    cronos = cronos_con_distancia(db, competicion)
    por_id = {c["id"]: c for c in cronos}
    respuestas = {
        (f["crono_id"], f["turno_id"]): f["disponible"]
        for f in db.execute(
            """SELECT d.crono_id, d.turno_id, d.disponible
                 FROM disponibilidad d
                 JOIN turnos t ON t.id = d.turno_id
                WHERE t.competicion_id = ?""",
            (competicion["id"],),
        )
    }

    # Opciones de cada turno: cronos activos según su respuesta, de más cerca a más lejos.
    grupos = {}
    for t in turnos:
        grupo = {1: [], None: [], 0: []}
        for c in cronos:
            if c["activo"]:
                grupo[respuestas.get((c["id"], t["id"]))].append(c)
        grupos[t["id"]] = [
            ("Disponibles", grupo[1]),
            ("Sin responder", grupo[None]),
            ("No disponibles", grupo[0]),
        ]

    filas = []
    for calle in range(1, calles + 1):
        celdas = []
        for t in turnos:
            celda = cuadrante.get(t["id"], {}).get(calle)
            if celda is None:
                celdas.append({"crono": None, "bloqueada": False, "aviso": None})
                continue
            crono = por_id[celda[0]]
            respuesta = respuestas.get((crono["id"], t["id"]))
            aviso = {0: "Dijo que no", None: "Sin responder"}.get(respuesta)
            if not crono["activo"]:
                aviso = "Inactivo"
            celdas.append({"crono": crono, "bloqueada": celda[1], "aviso": aviso})
        filas.append({"calle": calle, "celdas": celdas})

    vacias = [sum(1 for f in filas if f["celdas"][i]["crono"] is None) for i in range(len(turnos))]
    dias = {}
    for t in turnos:
        dias[t["fecha"]] = dias.get(t["fecha"], 0) + 1
    return render_template(
        "admin/competiciones/cuadrante.html",
        competicion=competicion,
        turnos=turnos,
        dias=dias,
        etiquetas=_etiquetas(turnos),
        momentos=MOMENTOS,
        grupos=grupos,
        filas=filas,
        vacias=vacias,
        originales=originales,
        errores=errores or {},
        turnos_ids=",".join(str(t["id"]) for t in turnos),
    )
