"""Resumen de una competición y cuadrante imprimible."""

from datetime import date

from flask import abort, render_template

from .. import resumen as dominio
from ..db import get_db
from ..validacion import MOMENTOS
from . import bp


def _resumen(id_: int) -> dominio.Resumen:
    try:
        return dominio.resumir(get_db(), id_)
    except (LookupError, OverflowError):  # OverflowError: id mayor que un INTEGER de SQLite
        abort(404)


def _dias(turnos) -> dict[str, list]:
    """{fecha: [turnos de ese día]} en orden."""
    dias: dict[str, list] = {}
    for t in turnos:
        dias.setdefault(t.fecha, []).append(t)
    return dias


@bp.route("/competiciones/<int:id_>")
def competicion_resumen(id_):
    r = _resumen(id_)
    return render_template(
        "admin/competiciones/resumen.html", r=r, dias=_dias(r.turnos), momentos=MOMENTOS
    )


@bp.route("/competiciones/<int:id_>/imprimir")
def competicion_imprimir(id_):
    r = _resumen(id_)
    return render_template(
        "admin/competiciones/imprimir.html",
        r=r,
        dias=_dias(r.turnos),
        momentos=MOMENTOS,
        hoy=date.today().isoformat(),
    )
