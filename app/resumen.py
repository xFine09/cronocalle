"""Resumen de una competición: respuestas, cobertura de calles y quién va dónde. Sin Flask.

Lo usan la página de resumen y el cuadrante imprimible del administrador.
"""

import sqlite3
from dataclasses import dataclass

from .geo import haversine
from .texto import normalizar


@dataclass(frozen=True)
class TurnoResumen:
    id: int
    fecha: str
    momento: str
    si: int  # respuestas de cronos activos
    no: int
    sin_responder: int
    calles: dict[int, int]  # calle -> crono_id (solo las ocupadas)
    bloqueadas: int
    vacias: int


@dataclass(frozen=True)
class CronoResumen:
    id: int
    nombre: str
    email: str | None
    telefono: str | None
    municipio: str
    km: float
    activo: bool
    respuestas: dict[int, int]  # turno_id -> disponible; sin clave = no ha respondido
    calles: dict[int, int]  # turno_id -> calle


@dataclass(frozen=True)
class Dudosa:
    """Asignación que conviene revisar: el crono no ha dicho que sí o está inactivo."""

    turno: TurnoResumen
    calle: int
    crono: CronoResumen
    motivo: str


@dataclass(frozen=True)
class Resumen:
    id: int
    nombre: str
    sede: str
    calles: int
    publicada: bool
    turnos: tuple[TurnoResumen, ...]
    cronos: dict[int, CronoResumen]  # activos y, aunque no lo estén, los asignados

    @property
    def total_calles(self) -> int:
        return self.calles * len(self.turnos)

    @property
    def vacias(self) -> int:
        return sum(t.vacias for t in self.turnos)

    @property
    def asignados(self) -> list[CronoResumen]:
        """Cronos con alguna calle, por nombre."""
        return sorted(
            (c for c in self.cronos.values() if c.calles),
            key=lambda c: (normalizar(c.nombre), c.id),
        )

    @property
    def pendientes(self) -> list[tuple[CronoResumen, int]]:
        """Cronos activos con turnos sin responder (y cuántos), de más cerca a más lejos."""
        ids = [t.id for t in self.turnos]
        filas = [
            (c, sum(1 for t in ids if t not in c.respuestas))
            for c in self.cronos.values()
            if c.activo
        ]
        filas = [(c, n) for c, n in filas if n]
        return sorted(filas, key=lambda f: (f[0].km, normalizar(f[0].nombre), f[0].id))

    @property
    def dudosas(self) -> list[Dudosa]:
        resultado = []
        for t in self.turnos:
            for calle, crono_id in sorted(t.calles.items()):
                crono = self.cronos[crono_id]
                if not crono.activo:
                    motivo = "Está inactivo"
                elif crono.respuestas.get(t.id) == 0:
                    motivo = "Dijo que no"
                elif t.id not in crono.respuestas:
                    motivo = "Sin responder"
                else:
                    continue
                resultado.append(Dudosa(t, calle, crono, motivo))
        return resultado


def resumir(db: sqlite3.Connection, competicion_id: int) -> Resumen:
    """Lanza LookupError si la competición no existe."""
    comp = db.execute(
        """SELECT c.id, c.nombre, c.publicada, s.nombre AS sede, s.calles, s.lat, s.lon
             FROM competiciones c JOIN sedes s ON s.id = c.sede_id
            WHERE c.id = ?""",
        (competicion_id,),
    ).fetchone()
    if comp is None:
        raise LookupError(f"No existe la competición {competicion_id}")
    id_, nombre, publicada, sede, n_calles, lat, lon = comp

    turnos = db.execute(
        "SELECT id, fecha, momento FROM turnos WHERE competicion_id = ? ORDER BY fecha, momento",
        (competicion_id,),
    ).fetchall()

    respuestas: dict[int, dict[int, int]] = {}
    for crono_id, turno_id, disponible in db.execute(
        """SELECT d.crono_id, d.turno_id, d.disponible
             FROM disponibilidad d JOIN turnos t ON t.id = d.turno_id
            WHERE t.competicion_id = ?""",
        (competicion_id,),
    ):
        respuestas.setdefault(crono_id, {})[turno_id] = disponible

    ocupadas: dict[int, dict[int, int]] = {}  # turno -> {calle: crono}
    bloqueadas: dict[int, int] = {}
    calles_de: dict[int, dict[int, int]] = {}  # crono -> {turno: calle}
    for turno_id, calle, crono_id, bloqueada in db.execute(
        """SELECT a.turno_id, a.calle, a.crono_id, a.bloqueada
             FROM asignaciones a JOIN turnos t ON t.id = a.turno_id
            WHERE t.competicion_id = ?""",
        (competicion_id,),
    ):
        ocupadas.setdefault(turno_id, {})[calle] = crono_id
        bloqueadas[turno_id] = bloqueadas.get(turno_id, 0) + bloqueada
        calles_de.setdefault(crono_id, {})[turno_id] = calle

    cronos = {}
    for f in db.execute(
        """SELECT c.id, c.nombre, c.email, c.telefono, c.activo,
                  m.nombre AS municipio, m.lat, m.lon
             FROM cronos c JOIN municipios m ON m.id = c.municipio_id"""
    ):
        if not f[4] and f[0] not in calles_de:
            continue
        cronos[f[0]] = CronoResumen(
            id=f[0],
            nombre=f[1],
            email=f[2],
            telefono=f[3],
            activo=bool(f[4]),
            municipio=f[5],
            km=haversine(f[6], f[7], lat, lon),
            respuestas=respuestas.get(f[0], {}),
            calles=calles_de.get(f[0], {}),
        )

    activos = [c for c in cronos.values() if c.activo]
    resumen_turnos = []
    for turno_id, fecha, momento in turnos:
        valores = [c.respuestas.get(turno_id) for c in activos]
        calles = ocupadas.get(turno_id, {})
        resumen_turnos.append(
            TurnoResumen(
                id=turno_id,
                fecha=fecha,
                momento=momento,
                si=valores.count(1),
                no=valores.count(0),
                sin_responder=valores.count(None),
                calles=calles,
                bloqueadas=bloqueadas.get(turno_id, 0),
                vacias=n_calles - len(calles),
            )
        )

    return Resumen(
        id=id_,
        nombre=nombre,
        sede=sede,
        calles=n_calles,
        publicada=bool(publicada),
        turnos=tuple(resumen_turnos),
        cronos=cronos,
    )
