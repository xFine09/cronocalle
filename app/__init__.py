import logging

from flask import Flask, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from config import SECRET_KEY_DESARROLLO, Config

MIN_SECRET_KEY = 32  # caracteres

# Sin JS ni estilos en línea: todo sale de /static. Nadie puede meter la app en un iframe.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)

log = logging.getLogger(__name__)


def _comprobar_configuracion(app: Flask) -> None:
    """Fuera de desarrollo y tests, no arranca con una SECRET_KEY de juguete."""
    clave = app.config["SECRET_KEY"] or ""
    if app.debug or app.testing:
        if clave == SECRET_KEY_DESARROLLO:
            log.warning("SECRET_KEY no está definida: se usa la clave de desarrollo.")
        return
    if clave == SECRET_KEY_DESARROLLO or len(clave) < MIN_SECRET_KEY:
        raise RuntimeError(
            f"Define SECRET_KEY con al menos {MIN_SECRET_KEY} caracteres aleatorios, por ejemplo: "
            "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
    hash_ = app.config["ADMIN_PASSWORD_HASH"]
    if not hash_:
        log.warning("ADMIN_PASSWORD_HASH está vacía: el acceso de administrador está desactivado.")
    elif hash_.count("$") != 2:
        log.error(
            "ADMIN_PASSWORD_HASH no tiene la forma metodo$sal$hash de Werkzeug. "
            "¿Se han perdido los «$» al pasarla (comillas, docker compose)?"
        )
    if not app.config["SESSION_COOKIE_SECURE"]:
        log.warning("BASE_URL no empieza por https://: la cookie de sesión viajará sin cifrar.")


def _cabeceras_seguridad(respuesta):
    cabeceras = respuesta.headers
    cabeceras.setdefault("Content-Security-Policy", CSP)
    cabeceras.setdefault("X-Content-Type-Options", "nosniff")
    cabeceras.setdefault("X-Frame-Options", "DENY")
    cabeceras.setdefault("Referrer-Policy", "same-origin")
    if request.is_secure:
        cabeceras.setdefault("Strict-Transport-Security", "max-age=31536000")
    return respuesta


def create_app(config_extra: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_extra:
        app.config.update(config_extra)
    _comprobar_configuracion(app)

    proxies = app.config["TRUSTED_PROXIES"]
    if proxies > 0:
        # Detrás de un proxy inverso: IP real del cliente (límite de login) y esquema https.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    from . import csrf, db, formato

    db.init_app(app)
    csrf.init_app(app)
    for filtro in (formato.fecha_es, formato.fecha_con_dia, formato.km_es):
        app.add_template_filter(filtro)

    from .admin import bp as admin_bp
    from .publico import bp as publico_bp

    app.register_blueprint(admin_bp)
    app.register_blueprint(publico_bp)
    app.after_request(_cabeceras_seguridad)

    @app.errorhandler(404)
    def no_encontrado(_error):
        return render_template("error_404.html"), 404

    @app.route("/")
    def raiz():
        return redirect(url_for("admin.inicio"))

    return app
