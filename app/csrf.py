"""Protección CSRF propia: un token por sesión que deben enviar los formularios."""

import hmac
import secrets

from flask import Flask, render_template, request, session

CLAVE = "csrf_token"
CABECERA = "X-CSRF-Token"  # para peticiones HTMX
METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def token_csrf() -> str:
    """Token de la sesión actual; se crea la primera vez que se pide."""
    if CLAVE not in session:
        session[CLAVE] = secrets.token_urlsafe(32)
    return session[CLAVE]


def _verificar():
    if request.method in METODOS_SEGUROS:
        return None
    esperado = session.get(CLAVE, "")
    enviado = request.form.get(CLAVE) or request.headers.get(CABECERA, "")
    if not esperado or not hmac.compare_digest(enviado.encode(), esperado.encode()):
        return render_template("error_csrf.html"), 400
    return None


def init_app(app: Flask) -> None:
    app.before_request(_verificar)
    app.jinja_env.globals["csrf_token"] = token_csrf
