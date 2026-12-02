import hashlib
import hmac

from flask import current_app, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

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
    error = None
    if request.method == "POST" and hash_contrasena:
        if _contrasena_correcta(hash_contrasena, request.form.get("contrasena", "")):
            session.clear()  # evita fijación de sesión y renueva el token CSRF
            session.permanent = True
            session[CLAVE_SESION] = _huella(hash_contrasena)
            flash("Has iniciado sesión.", "exito")
            return redirect(url_for("admin.inicio"))
        error = "Contraseña incorrecta."

    return render_template(
        "admin/login.html", error=error, activado=bool(hash_contrasena)
    ), (401 if error else 200)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Has cerrado la sesión.", "exito")
    return redirect(url_for("admin.login"))
