import sqlite3

from flask import flash, redirect, render_template, request, url_for

from ..db import get_db
from ..texto import normalizar
from ..tokens import nuevo_token
from ..validacion import validar_crono
from . import bp
from .comun import borrar_con_confirmacion, obtener_o_404

REPETIDO = "Ya hay un cronometrador con ese email."


@bp.route("/cronos/")
def cronos():
    filas = get_db().execute(
        """SELECT c.id, c.nombre, c.email, c.telefono, c.activo, m.nombre AS municipio
             FROM cronos c
             JOIN municipios m ON m.id = c.municipio_id"""
    ).fetchall()
    filas.sort(key=lambda f: normalizar(f["nombre"]))
    return render_template("admin/cronos/lista.html", cronos=filas)


@bp.route("/cronos/nuevo", methods=["GET", "POST"])
def crono_nuevo():
    return _formulario(None, {"activo": 1})


@bp.route("/cronos/<int:id_>/editar", methods=["GET", "POST"])
def crono_editar(id_):
    fila = obtener_o_404(
        """SELECT id, nombre, email, telefono, municipio_id, activo, token
             FROM cronos WHERE id = ?""",
        id_,
    )
    return _formulario(id_, dict(fila), token=fila["token"])


def _formulario(id_, valores, token=None):
    db = get_db()
    errores = {}
    if request.method == "POST":
        valores = request.form
        datos, errores = validar_crono(request.form)
        if "municipio_id" not in errores:
            existe = db.execute(
                "SELECT 1 FROM municipios WHERE id = ?", (datos["municipio_id"],)
            ).fetchone()
            if not existe:
                errores["municipio_id"] = "Ese municipio no existe."
        if "email" not in errores:
            otro = db.execute(
                "SELECT id FROM cronos WHERE email = ?", (datos["email"],)
            ).fetchone()
            if otro and otro["id"] != id_:
                errores["email"] = REPETIDO
        if not errores:
            fila = (
                datos["nombre"],
                datos["email"],
                datos["telefono"],
                datos["municipio_id"],
                datos["activo"],
            )
            try:
                with db:
                    if id_ is None:
                        db.execute(
                            """INSERT INTO cronos
                                   (nombre, email, telefono, municipio_id, activo, token)
                               VALUES (?, ?, ?, ?, ?, ?)""",
                            (*fila, nuevo_token()),
                        )
                    else:
                        db.execute(
                            """UPDATE cronos
                                  SET nombre = ?, email = ?, telefono = ?,
                                      municipio_id = ?, activo = ?
                                WHERE id = ?""",
                            (*fila, id_),
                        )
            except sqlite3.IntegrityError:
                errores["email"] = REPETIDO
            else:
                flash("Cronometrador guardado.", "exito")
                return redirect(url_for("admin.cronos"))

    municipios = db.execute("SELECT id, nombre FROM municipios").fetchall()
    municipios.sort(key=lambda f: normalizar(f["nombre"]))
    return render_template(
        "admin/cronos/formulario.html",
        id_=id_,
        valores=valores,
        errores=errores,
        municipios=municipios,
        token=token,
    )


@bp.route("/cronos/<int:id_>/token", methods=["POST"])
def crono_regenerar_token(id_):
    obtener_o_404("SELECT id FROM cronos WHERE id = ?", id_)
    db = get_db()
    with db:
        db.execute("UPDATE cronos SET token = ? WHERE id = ?", (nuevo_token(), id_))
    flash("Token regenerado. El anterior deja de ser válido.", "exito")
    return redirect(url_for("admin.crono_editar", id_=id_))


@bp.route("/cronos/<int:id_>/borrar", methods=["GET", "POST"])
def crono_borrar(id_):
    fila = obtener_o_404("SELECT nombre FROM cronos WHERE id = ?", id_)
    return borrar_con_confirmacion(
        id_=id_,
        sql="DELETE FROM cronos WHERE id = ?",
        titulo=f"Borrar a «{fila['nombre']}»",
        volver="admin.cronos",
        en_uso="No se puede borrar: tiene calles asignadas. Puedes marcarlo como inactivo.",
        aviso="También se borrarán sus respuestas de disponibilidad.",
    )
