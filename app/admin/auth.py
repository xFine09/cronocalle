import hashlib
import hmac
import math
import time

from flask import current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .. import limite_login
from ..db import get_db
from . import bp

CLAVE_SESION = "admin"


def _huella(hash_contrasena: str) -> str:
    """Liga la sesión a la contraseña vigente: si cambia el hash, la sesión caduca."""
    return hashlib.sha256(hash_contrasena.encode()).hexdigest()


def sesion_valida() -> bool:
    hash_contrasena = current_app.config["ADMIN_PASSWORD_HASH"]
    marca = session.get(CLAVE_SESION)
    if not hash_contrasena or not isinstance(marca, str):
        return False
    return hmac.compare_digest(marca.encode(), _huella(hash_contrasena).encode())


def _contrasena_correcta(hash_contrasena: str, contrasena: str) -> bool:
    try:
        return check_password_hash(hash_contrasena, contrasena)
    except ValueError:
        current_app.logger.error("ADMIN_PASSWORD_HASH no es un hash de Werkzeug válido.")
        return False


@bp.route("/login", methods=["GET", "POST"])
def login():
    if sesion_valida():
        return redirect(url_for("admin.inicio"))

    hash_contrasena = current_app.config["ADMIN_PASSWORD_HASH"]
    error, estado, cabeceras = None, 200, {}
    if request.method == "POST" and hash_contrasena:
        db = get_db()
        ip = limite_login.clave(request.remote_addr)
        espera = limite_login.reservar_intento(db, ip, time.time())
        if espera:
            minutos = math.ceil(espera / 60)
            error = (
                "Demasiados intentos fallidos. Vuelve a probar dentro de "
                f"{minutos} {'minuto' if minutos == 1 else 'minutos'}."
            )
            estado, cabeceras = 429, {"Retry-After": str(espera)}
            current_app.logger.warning("Login bloqueado por exceso de intentos desde %s.", ip)
        elif _contrasena_correcta(hash_contrasena, request.form.get("contrasena", "")):
            limite_login.olvidar(db, ip)
            session.clear()  # evita fijación de sesión y renueva el token CSRF
            session.permanent = True
            session[CLAVE_SESION] = _huella(hash_contrasena)
            flash("Has iniciado sesión.", "exito")
            return redirect(url_for("admin.inicio"))
        else:
            error, estado = "Contraseña incorrecta.", 401
            current_app.logger.warning("Contraseña de administrador incorrecta desde %s.", ip)

    return render_template(
        "admin/login.html", error=error, activado=bool(hash_contrasena)
    ), estado, cabeceras


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Has cerrado la sesión.", "exito")
    return redirect(url_for("admin.login"))
