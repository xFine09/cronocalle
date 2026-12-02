import sqlite3
from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for

from ..db import get_db
from ..formato import fecha_es
from ..texto import normalizar
from ..validacion import MAX_DIAS, MOMENTOS, numero_de_dias, validar_competicion
from . import bp
from .comun import borrar_con_confirmacion, obtener_o_404

CAMBIADA = "Los turnos han cambiado desde que abriste el formulario. Revísalos y vuelve a guardar."


@bp.route("/competiciones/")
def competiciones():
    db = get_db()
    # {competición: {fecha: [momentos]}}, con las fechas en orden.
    dias = {}
    for t in db.execute(
        "SELECT competicion_id, fecha, momento FROM turnos ORDER BY fecha, momento"
    ):
        momentos = dias.setdefault(t["competicion_id"], {}).setdefault(t["fecha"], [])
        momentos.append(MOMENTOS[t["momento"]].lower())

    filas = db.execute(
        """SELECT c.id, c.nombre, c.publicada, s.nombre AS sede
             FROM competiciones c
             JOIN sedes s ON s.id = c.sede_id"""
    ).fetchall()
    lista = [
        {
            **dict(f),
            "inicio": min(dias[f["id"]]),
            "fin": max(dias[f["id"]]),
            "dias": [(d, " y ".join(m).capitalize()) for d, m in dias[f["id"]].items()],
        }
        for f in filas
        if f["id"] in dias
    ]
    lista.sort(key=lambda c: normalizar(c["nombre"]))
    hoy = date.today().isoformat()
    # Una competición sigue siendo «próxima» hasta que pasa su último día.
    proximas = sorted((c for c in lista if c["fin"] >= hoy), key=lambda c: c["inicio"])
    # Las pasadas, de la más reciente a la más antigua.
    pasadas = sorted(
        (c for c in lista if c["fin"] < hoy), key=lambda c: c["fin"], reverse=True
    )
    return render_template(
        "admin/competiciones/lista.html", proximas=proximas, pasadas=pasadas
    )


@bp.route("/competiciones/<int:id_>/publicar", methods=["POST"])
def competicion_publicar(id_):
    """`publicada` = «1» publica; «0» retira. Explícito, no alterna: un doble clic no lo deshace."""
    fila = obtener_o_404("SELECT nombre FROM competiciones WHERE id = ?", id_)
    publicar = request.form.get("publicada")
    if publicar not in ("1", "0"):
        abort(400)
    db = get_db()
    with db:
        db.execute("UPDATE competiciones SET publicada = ? WHERE id = ?", (int(publicar), id_))
    if publicar == "1":
        flash(f"«{fila['nombre']}» publicada: los cronos ya ven sus calles.", "exito")
    else:
        flash(f"«{fila['nombre']}» ya no está publicada: los cronos no ven sus calles.", "exito")
    return redirect(url_for("admin.competiciones"))


@bp.route("/competiciones/nueva", methods=["GET", "POST"])
def competicion_nueva():
    return _formulario(None, {"num_dias": 1, "dia1_manana": "1", "dia1_tarde": "1"})


@bp.route("/competiciones/<int:id_>/editar", methods=["GET", "POST"])
def competicion_editar(id_):
    fila = obtener_o_404("SELECT id, nombre, sede_id FROM competiciones WHERE id = ?", id_)
    return _formulario(id_, {**dict(fila), **_valores_dias(id_)})


def _turnos_guardados(id_: int | None) -> dict[int, sqlite3.Row]:
    """{id: fila} de los turnos de la competición."""
    if id_ is None:
        return {}
    filas = get_db().execute(
        "SELECT id, fecha, momento FROM turnos WHERE competicion_id = ? ORDER BY fecha", (id_,)
    )
    return {f["id"]: f for f in filas}


def _valores_dias(id_: int) -> dict:
    """Campos de días del formulario tal como están guardados."""
    valores, numeros = {}, {}
    for t in _turnos_guardados(id_).values():
        n = numeros.setdefault(t["fecha"], len(numeros) + 1)
        valores[f"dia{n}_fecha"] = t["fecha"]
        valores[f"dia{n}_{t['momento']}"] = "1"
        valores[f"dia{n}_{t['momento']}_id"] = t["id"]
    valores["num_dias"] = max(len(numeros), 1)
    return valores


def _formulario(id_, valores):
    db = get_db()
    errores = {}
    if request.method == "POST" and request.form.get("accion") == "anadir_dia":
        # No guarda nada: devuelve lo escrito con una fila más.
        dias = min(numero_de_dias(request.form) + 1, MAX_DIAS)
        valores = {**request.form.to_dict(), "num_dias": dias}
    elif request.method == "POST":
        datos, errores = validar_competicion(request.form)
        with db:
            # Bloquea la escritura desde ya: lo que se comprueba no cambia antes de guardar.
            db.execute("BEGIN IMMEDIATE")
            if "sede_id" not in errores:
                existe = db.execute(
                    "SELECT 1 FROM sedes WHERE id = ?", (datos["sede_id"],)
                ).fetchone()
                if not existe:
                    errores["sede_id"] = "Esa sede no existe."
            enviados = sorted(
                (t["id"], t["momento"]) for t in datos["turnos"] if t["id"] is not None
            )
            guardados = sorted((t["id"], t["momento"]) for t in _turnos_guardados(id_).values())
            if enviados != guardados:
                # Formulario atrasado (doble envío, otra pestaña): no se borra nada a ciegas.
                valores = {
                    "nombre": request.form.get("nombre"),
                    "sede_id": request.form.get("sede_id"),
                    **_valores_dias(id_),
                }
                errores = {"turnos": CAMBIADA}
            else:
                valores = request.form
                borrado = None if errores else _guardar(db, id_, datos)
        if not errores:
            flash("Competición guardada.", "exito")
            for mensaje in borrado:
                flash(mensaje, "exito")
            return redirect(url_for("admin.competiciones"))

    sedes = db.execute("SELECT id, nombre, calles FROM sedes").fetchall()
    sedes.sort(key=lambda f: normalizar(f["nombre"]))
    return render_template(
        "admin/competiciones/formulario.html",
        id_=id_,
        valores=valores,
        errores=errores,
        sedes=sedes,
        num_dias=numero_de_dias({"num_dias": str(valores.get("num_dias"))}),
        max_dias=MAX_DIAS,
        momentos=MOMENTOS,
    )


def _guardar(db: sqlite3.Connection, id_: int | None, datos: dict) -> list[str]:
    """Crea o actualiza la competición dentro de la transacción abierta.

    Devuelve los avisos sobre asignaciones y disponibilidades borradas.
    """
    avisos = []
    fila = (datos["nombre"], datos["sede_id"])
    sede_anterior = None
    guardados = _turnos_guardados(id_)
    if id_ is None:
        id_ = db.execute(
            "INSERT INTO competiciones (nombre, sede_id) VALUES (?, ?)", fila
        ).lastrowid
    else:
        sede_anterior = db.execute(
            "SELECT sede_id FROM competiciones WHERE id = ?", (id_,)
        ).fetchone()["sede_id"]
        db.execute(
            "UPDATE competiciones SET nombre = ?, sede_id = ? WHERE id = ?", (*fila, id_)
        )

    # Primero los borrados, para dejar libre el hueco que pueda ocupar otro turno.
    for turno in datos["turnos"]:
        if turno["id"] is not None and turno["fecha"] is None:
            totales = db.execute(
                """SELECT (SELECT COUNT(*) FROM asignaciones WHERE turno_id = ?) AS asignaciones,
                          (SELECT COUNT(*) FROM disponibilidad WHERE turno_id = ?) AS respuestas""",
                (turno["id"], turno["id"]),
            ).fetchone()
            # ON DELETE CASCADE se lleva sus asignaciones y disponibilidades.
            db.execute("DELETE FROM turnos WHERE id = ?", (turno["id"],))
            if totales["asignaciones"] or totales["respuestas"]:
                anterior = guardados[turno["id"]]
                avisos.append(
                    f"Al quitar el turno de {MOMENTOS[anterior['momento']].lower()} del "
                    f"{fecha_es(anterior['fecha'])} se han borrado "
                    f"asignaciones: {totales['asignaciones']}; "
                    f"respuestas de disponibilidad: {totales['respuestas']}."
                )

    # Los turnos que cambian de día conservan su id y, con él, sus datos. Pasan antes por
    # una fecha provisional: al correr los días, uno puede ocupar la fecha que otro deja.
    movidos = [
        t for t in datos["turnos"]
        if t["id"] is not None and t["fecha"] and t["fecha"] != guardados[t["id"]]["fecha"]
    ]
    for i, turno in enumerate(movidos):
        provisional = (date.min + timedelta(days=i)).isoformat()
        db.execute("UPDATE turnos SET fecha = ? WHERE id = ?", (provisional, turno["id"]))
    for turno in movidos:
        db.execute("UPDATE turnos SET fecha = ? WHERE id = ?", (turno["fecha"], turno["id"]))

    for turno in datos["turnos"]:
        if turno["id"] is None:
            db.execute(
                "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, ?, ?)",
                (id_, turno["fecha"], turno["momento"]),
            )

    # Al cambiar de sede sobran las asignaciones de calles que la nueva no tiene,
    # estén bloqueadas o no. La disponibilidad es por turno y se conserva.
    if sede_anterior is not None and sede_anterior != datos["sede_id"]:
        borradas = db.execute(
            """DELETE FROM asignaciones
                WHERE turno_id IN (SELECT id FROM turnos WHERE competicion_id = ?)
                  AND calle > (SELECT calles FROM sedes WHERE id = ?)""",
            (id_, datos["sede_id"]),
        ).rowcount
        if borradas:
            avisos.append(
                f"Asignaciones borradas por estar en calles que la nueva sede no tiene: {borradas}."
            )
    return avisos


@bp.route("/competiciones/<int:id_>/borrar", methods=["GET", "POST"])
def competicion_borrar(id_):
    fila = obtener_o_404("SELECT nombre FROM competiciones WHERE id = ?", id_)
    return borrar_con_confirmacion(
        id_=id_,
        sql="DELETE FROM competiciones WHERE id = ?",
        titulo=f"Borrar la competición «{fila['nombre']}»",
        volver="admin.competiciones",
        en_uso="No se puede borrar: la competición está en uso.",
        aviso="También se borrarán sus turnos, disponibilidades y asignaciones.",
    )
