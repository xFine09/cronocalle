import sqlite3

from flask import flash, redirect, render_template, request, url_for

from ..db import get_db
from ..texto import normalizar
from ..validacion import MAX_CALLES, validar_sede
from . import bp
from .comun import borrar_con_confirmacion, nombre_repetido, obtener_o_404

REPETIDA = "Ya existe una sede con ese nombre."


@bp.route("/sedes/")
def sedes():
    filas = get_db().execute("SELECT id, nombre, lat, lon, calles FROM sedes").fetchall()
    filas.sort(key=lambda f: normalizar(f["nombre"]))
    return render_template("admin/sedes/lista.html", sedes=filas)


@bp.route("/sedes/nueva", methods=["GET", "POST"])
def sede_nueva():
    return _formulario(None, {})


@bp.route("/sedes/<int:id_>/editar", methods=["GET", "POST"])
def sede_editar(id_):
    fila = obtener_o_404("SELECT id, nombre, lat, lon, calles FROM sedes WHERE id = ?", id_)
    return _formulario(id_, dict(fila))


def _calle_mas_alta_asignada(sede_id: int) -> int:
    fila = get_db().execute(
        """SELECT COALESCE(MAX(a.calle), 0)
             FROM asignaciones a
             JOIN turnos t ON t.id = a.turno_id
             JOIN competiciones c ON c.id = t.competicion_id
            WHERE c.sede_id = ?""",
        (sede_id,),
    ).fetchone()
    return fila[0]


def _formulario(id_, valores):
    errores = {}
    if request.method == "POST":
        valores = request.form
        datos, errores = validar_sede(request.form)
        db = get_db()
        if "nombre" not in errores:
            filas = db.execute("SELECT id, nombre FROM sedes")
            if nombre_repetido(filas, datos["nombre"], id_):
                errores["nombre"] = REPETIDA
        # calle <= sedes.calles no se puede expresar en el esquema: se comprueba aquí.
        if id_ is not None and "calles" not in errores:
            ocupada = _calle_mas_alta_asignada(id_)
            if datos["calles"] < ocupada:
                errores["calles"] = (
                    f"Hay cronometradores asignados hasta la calle {ocupada}; "
                    "cambia esas asignaciones antes de reducir las calles."
                )
        if not errores:
            fila = (datos["nombre"], datos["lat"], datos["lon"], datos["calles"])
            try:
                with db:
                    if id_ is None:
                        db.execute(
                            "INSERT INTO sedes (nombre, lat, lon, calles) VALUES (?, ?, ?, ?)",
                            fila,
                        )
                    else:
                        db.execute(
                            "UPDATE sedes SET nombre = ?, lat = ?, lon = ?, calles = ? WHERE id = ?",
                            (*fila, id_),
                        )
            except sqlite3.IntegrityError:
                errores["nombre"] = REPETIDA
            else:
                flash("Sede guardada.", "exito")
                return redirect(url_for("admin.sedes"))
    return render_template(
        "admin/sedes/formulario.html",
        id_=id_,
        valores=valores,
        errores=errores,
        max_calles=MAX_CALLES,
    )


@bp.route("/sedes/<int:id_>/borrar", methods=["GET", "POST"])
def sede_borrar(id_):
    fila = obtener_o_404("SELECT nombre FROM sedes WHERE id = ?", id_)
    return borrar_con_confirmacion(
        id_=id_,
        sql="DELETE FROM sedes WHERE id = ?",
        titulo=f"Borrar la sede «{fila['nombre']}»",
        volver="admin.sedes",
        en_uso="No se puede borrar: hay competiciones en esta sede.",
    )
