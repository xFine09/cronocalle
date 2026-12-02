import logging

from flask import Flask, redirect, render_template, url_for

from config import SECRET_KEY_DESARROLLO, Config


def create_app(config_extra: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_extra:
        app.config.update(config_extra)

    if app.config["SECRET_KEY"] == SECRET_KEY_DESARROLLO and not app.debug:
        logging.getLogger(__name__).warning(
            "SECRET_KEY no está definida: se usa la clave de desarrollo."
        )

    from . import csrf, db, formato

    db.init_app(app)
    csrf.init_app(app)
    for filtro in (formato.fecha_es, formato.fecha_con_dia, formato.km_es):
        app.add_template_filter(filtro)

    from .admin import bp as admin_bp
    from .publico import bp as publico_bp

    app.register_blueprint(admin_bp)
    app.register_blueprint(publico_bp)

    @app.errorhandler(404)
    def no_encontrado(_error):
        return render_template("error_404.html"), 404

    @app.route("/")
    def raiz():
        return redirect(url_for("admin.inicio"))

    return app
