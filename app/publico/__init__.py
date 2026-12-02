"""Portal público del cronometrador: /c/<token>. Sin sesión de administrador; el token es la llave."""

from datetime import date

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from .. import disponibilidad
from ..db import get_db
from ..texto import normalizar
from ..validacion import MOMENTOS, validar_residencia, validar_respuestas

bp = Blueprint("publico", __name__, url_prefix="/c")


@bp.after_request
def cabeceras(respuesta):
    """La URL lleva el token: que no se cachee, no salga en Referer ni lo indexe un buscador."""
    respuesta.headers["Cache-Control"] = "no-store"
    respuesta.headers["Referrer-Policy"] = "no-referrer"
    respuesta.headers["X-Robots-Tag"] = "noindex, nofollow"
    return respuesta


def _crono_o_404(token: str):
    fila = get_db().execute(
        """SELECT c.id, c.nombre, c.municipio_id, m.nombre AS municipio
             FROM cronos c
             JOIN municipios m ON m.id = c.municipio_id
            WHERE c.token = ?""",
        (token,),
    ).fetchone()
    if fila is None:
        abort(404)
    return fila


def _competiciones(crono_id: int, competicion_id: int | None = None) -> list[dict]:
    """Competiciones con algún turno de hoy en adelante, con los turnos que quedan.

    Cada turno lleva la respuesta del crono (`disponible`: 1, 0 o None) y, solo si la
    competición está publicada, su calle (`calle`).
    """
    filas = get_db().execute(
        """SELECT c.id AS competicion_id, c.nombre, c.publicada, s.nombre AS sede,
                  t.id AS turno_id, t.fecha, t.momento, d.disponible, a.calle
             FROM turnos t
             JOIN competiciones c ON c.id = t.competicion_id
             JOIN sedes s ON s.id = c.sede_id
             LEFT JOIN disponibilidad d ON d.turno_id = t.id AND d.crono_id = :crono
             LEFT JOIN asignaciones a ON a.turno_id = t.id AND a.crono_id = :crono
            WHERE t.fecha >= :hoy AND (:competicion IS NULL OR c.id = :competicion)
            ORDER BY t.fecha, t.momento""",
        {"crono": crono_id, "hoy": date.today().isoformat(), "competicion": competicion_id},
    )
    competiciones: dict[int, dict] = {}
    for f in filas:
        c = competiciones.setdefault(
            f["competicion_id"],
            {
                "id": f["competicion_id"],
                "nombre": f["nombre"],
                "sede": f["sede"],
                "publicada": bool(f["publicada"]),
                "turnos": [],
            },
        )
        c["turnos"].append(
            {
                "id": f["turno_id"],
                "fecha": f["fecha"],
                "momento": MOMENTOS[f["momento"]],
                "disponible": f["disponible"],
                # Sin publicar, el crono no ve la asignación aunque exista.
                "calle": f["calle"] if f["publicada"] else None,
            }
        )
    # Ya vienen con sus turnos en orden; la que empieza antes, primero.
    return sorted(
        competiciones.values(), key=lambda c: (c["turnos"][0]["fecha"], normalizar(c["nombre"]))
    )


@bp.route("/<token>")
def portal(token):
    crono = _crono_o_404(token)
    municipios = get_db().execute("SELECT id, nombre FROM municipios").fetchall()
    municipios.sort(key=lambda m: normalizar(m["nombre"]))
    return render_template(
        "publico/portal.html",
        crono=crono,
        competiciones=_competiciones(crono["id"]),
        municipios=municipios,
    )


@bp.route("/<token>/municipio", methods=["POST"])
def cambiar_municipio(token):
    crono = _crono_o_404(token)
    db = get_db()
    datos, errores = validar_residencia(request.form)
    if not errores and not db.execute(
        "SELECT 1 FROM municipios WHERE id = ?", (datos["municipio_id"],)
    ).fetchone():
        errores["municipio_id"] = "Ese municipio no existe."
    if errores:
        flash(errores["municipio_id"], "error")
    else:
        with db:
            db.execute(
                "UPDATE cronos SET municipio_id = ? WHERE id = ?", (datos["municipio_id"], crono["id"])
            )
        flash("Municipio actualizado.", "exito")
    return redirect(url_for("publico.portal", token=token, _anchor="residencia"))


@bp.route("/<token>/disponibilidad", methods=["POST"])
def responder(token):
    crono = _crono_o_404(token)
    try:
        competicion_id = int(request.form.get("competicion_id", ""))
    except ValueError:
        abort(400)
    if not 0 < competicion_id < 2**62:  # fuera de lo que cabe en un INTEGER de SQLite
        abort(404)
    competiciones = _competiciones(crono["id"], competicion_id)
    if not competiciones:  # no existe, o ya pasó
        abort(404)
    turnos = competiciones[0]["turnos"]

    respuestas, errores = validar_respuestas(request.form, [t["id"] for t in turnos])
    if errores:
        flash(errores["respuestas"], "error")
    elif not respuestas:
        flash("No has elegido ninguna respuesta.", "error")
    else:
        db = get_db()
        with db:
            disponibilidad.guardar(
                db, ((crono["id"], turno, valor) for turno, valor in respuestas.items())
            )
        flash("Disponibilidad guardada.", "exito")
    return redirect(url_for("publico.portal", token=token, _anchor=f"competicion-{competicion_id}"))
