import sqlite3

from flask import current_app, flash, redirect, render_template, request, url_for

from .. import carga_municipios as carga
from .. import importacion as imp
from ..db import get_db
from ..texto import normalizar
from ..validacion import validar_municipio
from . import bp
from .comun import borrar_con_confirmacion, nombre_repetido, obtener_o_404

REPETIDO = "Ya existe un municipio con ese nombre."


@bp.route("/municipios/")
def municipios():
    filas = get_db().execute("SELECT id, nombre, lat, lon FROM municipios").fetchall()
    # Se ordena en Python para que «Écija» no quede detrás de la Z.
    filas.sort(key=lambda f: normalizar(f["nombre"]))
    return render_template("admin/municipios/lista.html", municipios=filas)


@bp.route("/municipios/nuevo", methods=["GET", "POST"])
def municipio_nuevo():
    return _formulario(None, {})


@bp.route("/municipios/<int:id_>/editar", methods=["GET", "POST"])
def municipio_editar(id_):
    fila = obtener_o_404("SELECT id, nombre, lat, lon FROM municipios WHERE id = ?", id_)
    return _formulario(id_, dict(fila))


def _formulario(id_, valores):
    errores = {}
    if request.method == "POST":
        valores = request.form
        datos, errores = validar_municipio(request.form)
        db = get_db()
        if "nombre" not in errores:
            filas = db.execute("SELECT id, nombre FROM municipios")
            if nombre_repetido(filas, datos["nombre"], id_):
                errores["nombre"] = REPETIDO
        if not errores:
            try:
                with db:
                    if id_ is None:
                        db.execute(
                            "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)",
                            (datos["nombre"], datos["lat"], datos["lon"]),
                        )
                    else:
                        db.execute(
                            "UPDATE municipios SET nombre = ?, lat = ?, lon = ? WHERE id = ?",
                            (datos["nombre"], datos["lat"], datos["lon"], id_),
                        )
            except sqlite3.IntegrityError:  # alta simultánea con el mismo nombre
                errores["nombre"] = REPETIDO
            else:
                flash("Municipio guardado.", "exito")
                return redirect(url_for("admin.municipios"))
    return render_template(
        "admin/municipios/formulario.html", id_=id_, valores=valores, errores=errores
    )


@bp.route("/municipios/<int:id_>/borrar", methods=["GET", "POST"])
def municipio_borrar(id_):
    fila = obtener_o_404("SELECT nombre FROM municipios WHERE id = ?", id_)
    return borrar_con_confirmacion(
        id_=id_,
        sql="DELETE FROM municipios WHERE id = ?",
        titulo=f"Borrar el municipio «{fila['nombre']}»",
        volver="admin.municipios",
        en_uso="No se puede borrar: hay cronometradores de este municipio.",
    )


# --- Carga desde CSV --------------------------------------------------------


@bp.route("/municipios/cargar", methods=["GET", "POST"])
def municipios_cargar():
    error = None
    if request.method == "POST":
        subido = request.files.get("fichero")
        contenido = subido.read() if subido else b""
        if not contenido:
            error = "Elige el fichero CSV."
        else:
            try:
                carga.columnas(imp.leer(contenido))
            except imp.ErrorCSV as e:
                error = str(e)
            else:
                fichero = imp.guardar_fichero(current_app.config["UPLOAD_DIR"], contenido)
                return redirect(url_for("admin.municipios_cargar_previa", fichero=fichero))
    return render_template("admin/municipios/cargar.html", error=error)


@bp.route("/municipios/cargar/<fichero>", methods=["GET", "POST"])
def municipios_cargar_previa(fichero):
    """GET: vista previa (no escribe). POST: confirmar."""
    ruta = imp.ruta_fichero(current_app.config["UPLOAD_DIR"], fichero)
    if ruta is None:
        flash("Ese fichero ya no está disponible. Súbelo de nuevo.", "error")
        return redirect(url_for("admin.municipios_cargar"))
    try:
        tabla = imp.leer(ruta.read_bytes())
        carga.columnas(tabla)
    except imp.ErrorCSV as e:
        flash(str(e), "error")
        return redirect(url_for("admin.municipios_cargar"))

    db = get_db()
    if request.method == "POST":
        actualizar = request.form.get("actualizar") == "1"
        with db:
            db.execute("BEGIN IMMEDIATE")
            # Se vuelve a analizar con lo que hay ahora, ya con la escritura bloqueada.
            anadidos, actualizados = carga.aplicar(db, carga.analizar(db, tabla), actualizar)
        ruta.unlink(missing_ok=True)
        mensaje = f"Municipios añadidos: {anadidos}."
        if actualizar:
            mensaje += f" Coordenadas actualizadas: {actualizados}."
        flash(mensaje, "exito")
        return redirect(url_for("admin.municipios"))

    return render_template(
        "admin/municipios/cargar_previa.html", c=carga.analizar(db, tabla), fichero=fichero
    )
