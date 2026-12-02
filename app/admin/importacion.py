"""Importación de la disponibilidad desde el CSV de un Google Form.

Subir → mapear columnas → vista previa → confirmar. Entre pasos el CSV vive en
UPLOAD_DIR con un nombre aleatorio, que viaja en la URL; se borra al confirmar.
"""

from flask import current_app, flash, redirect, render_template, request, url_for

from .. import importacion as imp
from ..db import get_db
from ..formato import fecha_con_dia
from ..validacion import MOMENTOS
from . import bp
from .comun import obtener_o_404, turnos_de

SQL_COMPETICION = """SELECT c.id, c.nombre, s.nombre AS sede, s.calles
                       FROM competiciones c JOIN sedes s ON s.id = c.sede_id
                      WHERE c.id = ?"""


def _directorio():
    return current_app.config["UPLOAD_DIR"]


def _turnos(db, id_):
    return [imp.Turno(t["id"], t["fecha"], t["momento"]) for t in turnos_de(db, id_)]


def _letra(i: int) -> str:
    """Índice de columna como en la hoja de cálculo: 0 -> A, 26 -> AA."""
    letras = ""
    i += 1
    while i:
        i, resto = divmod(i - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _columnas(tabla) -> list[tuple[int, str, str, list[str]]]:
    return [(i, _letra(i), c, tabla.valores(i)) for i, c in enumerate(tabla.cabeceras)]


def _etiqueta(t: imp.Turno) -> str:
    return f"{fecha_con_dia(t.fecha)}, {MOMENTOS[t.momento].lower()}"


def _tabla_o_volver(id_, fichero):
    """(tabla, None) o (None, respuesta de redirección) si el fichero ya no sirve."""
    ruta = imp.ruta_fichero(_directorio(), fichero)
    if ruta is None:
        flash("Ese fichero ya no está disponible. Súbelo de nuevo.", "error")
        return None, redirect(url_for("admin.competicion_importar", id_=id_))
    try:
        return imp.leer(ruta.read_bytes()), None
    except imp.ErrorCSV as error:
        flash(str(error), "error")
        return None, redirect(url_for("admin.competicion_importar", id_=id_))


@bp.route("/competiciones/<int:id_>/importar", methods=["GET", "POST"])
def competicion_importar(id_):
    competicion = obtener_o_404(SQL_COMPETICION, id_)
    error = None
    if request.method == "POST":
        subido = request.files.get("fichero")
        contenido = subido.read() if subido else b""
        if not contenido:
            error = "Elige el fichero CSV."
        else:
            try:
                imp.leer(contenido)
            except imp.ErrorCSV as e:
                error = str(e)
            else:
                fichero = imp.guardar_fichero(_directorio(), contenido)
                return redirect(url_for("admin.competicion_importar_mapeo", id_=id_, fichero=fichero))
    return render_template("admin/importacion/subir.html", competicion=competicion, error=error)


@bp.route("/competiciones/<int:id_>/importar/<fichero>", methods=["GET", "POST"])
def competicion_importar_mapeo(id_, fichero):
    """GET: formulario de mapeo con lo autodetectado. POST: vista previa (no escribe)."""
    competicion = obtener_o_404(SQL_COMPETICION, id_)
    tabla, volver = _tabla_o_volver(id_, fichero)
    if volver:
        return volver
    db = get_db()
    turnos = _turnos(db, id_)
    turnos_ids = [t.id for t in turnos]

    texto_turnos = ",".join(map(str, turnos_ids))
    valores, errores = imp.valores_de(imp.autodetectar(tabla, turnos)), {}
    if request.method == "POST" and request.form.get("turnos") != texto_turnos:
        # Los turnos han cambiado desde que se abrió el formulario: mapeo nuevo.
        flash("Los turnos de la competición han cambiado. Revisa las columnas.", "error")
    elif request.method == "POST":
        mapeo, errores, valores = imp.validar_mapeo(request.form, len(tabla.cabeceras), turnos_ids)
        if request.form.get("editar"):
            errores = {}  # «Cambiar columnas» desde la vista previa
        elif mapeo is not None:
            municipios = dict(db.execute("SELECT id, nombre FROM municipios").fetchall())
            return render_template(
                "admin/importacion/previa.html",
                competicion=competicion,
                fichero=fichero,
                turnos=[t for t in turnos if t.id in mapeo.turnos],
                etiqueta=_etiqueta,
                municipios=municipios,
                valores=valores,
                a=imp.analizar(db, tabla, mapeo),
                turnos_ids=texto_turnos,
            )

    return render_template(
        "admin/importacion/mapeo.html",
        competicion=competicion,
        fichero=fichero,
        turnos=turnos,
        etiqueta=_etiqueta,
        columnas=_columnas(tabla),
        filas=len(tabla.filas),
        valores=valores,
        errores=errores,
        turnos_ids=texto_turnos,
    )


@bp.route("/competiciones/<int:id_>/importar/<fichero>/confirmar", methods=["POST"])
def competicion_importar_confirmar(id_, fichero):
    obtener_o_404(SQL_COMPETICION, id_)
    tabla, volver = _tabla_o_volver(id_, fichero)
    if volver:
        return volver
    db = get_db()
    with db:
        # Se vuelve a analizar con lo que hay ahora en la base, ya con la escritura bloqueada.
        db.execute("BEGIN IMMEDIATE")
        turnos_ids = [t["id"] for t in turnos_de(db, id_)]
        mapeo, errores, _ = imp.validar_mapeo(request.form, len(tabla.cabeceras), turnos_ids)
        if mapeo is not None:
            analisis = imp.analizar(db, tabla, mapeo)
            imp.aplicar(db, analisis)
    if mapeo is None:
        for mensaje in dict.fromkeys(errores.values()):
            flash(mensaje, "error")
        return redirect(url_for("admin.competicion_importar_mapeo", id_=id_, fichero=fichero))

    ruta = imp.ruta_fichero(_directorio(), fichero)
    if ruta is not None:
        ruta.unlink(missing_ok=True)
    n, altas = len(analisis.respuestas), len(analisis.altas)
    partes = [f"{n} {'respuesta importada' if n == 1 else 'respuestas importadas'}"]
    if altas:
        partes.append(f"{altas} {'alta' if altas == 1 else 'altas'} de cronometrador")
    if analisis.cambios_municipio:
        partes.append(f"{len(analisis.cambios_municipio)} con municipio actualizado")
    partes.append(f"{analisis.cambios} {'celda cambiada' if analisis.cambios == 1 else 'celdas cambiadas'}")
    flash("Importación hecha: " + ", ".join(partes) + ".", "exito")
    if analisis.errores:
        e = len(analisis.errores)
        flash(f"{e} {'fila no se ha importado' if e == 1 else 'filas no se han importado'} por errores.", "error")
    return redirect(url_for("admin.competicion_disponibilidad", id_=id_))
