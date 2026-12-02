from flask import Blueprint, redirect, render_template, request, url_for

from ..db import get_db

bp = Blueprint("admin", __name__, url_prefix="/admin")

from . import (  # noqa: E402,F401  (registran rutas en bp)
    auth,
    competiciones,
    cronos,
    cuadrante,
    importacion,
    matriz,
    municipios,
    resumen,
    sedes,
)


@bp.before_request
def exigir_admin():
    """Toda ruta de /admin exige sesión de administrador, salvo el propio login."""
    if request.endpoint != "admin.login" and not auth.sesion_valida():
        return redirect(url_for("admin.login"))
    return None


@bp.after_request
def sin_cache(respuesta):
    """Las páginas del admin llevan emails y teléfonos: que no queden en la caché del navegador."""
    respuesta.headers.setdefault("Cache-Control", "no-store")
    return respuesta


@bp.app_context_processor
def contexto_admin():
    return {"es_admin": auth.sesion_valida()}


@bp.route("/")
def inicio():
    totales = get_db().execute(
        """SELECT (SELECT COUNT(*) FROM municipios) AS municipios,
                  (SELECT COUNT(*) FROM sedes) AS sedes,
                  (SELECT COUNT(*) FROM cronos) AS cronos,
                  (SELECT COUNT(*) FROM competiciones) AS competiciones"""
    ).fetchone()
    return render_template("admin/inicio.html", totales=totales)
