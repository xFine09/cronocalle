"""Propuesta de asignación automática de calles. Sin dependencias de Flask.

`calcular` es pura (solo datos en memoria) y contiene las reglas; `proponer_asignacion`
lee la base y se la pasa. Ninguna de las dos escribe: para eso están `aplicar` (la
propuesta) y `guardar_turnos` (el cuadrante editado a mano), que trabajan dentro de la
transacción que abra quien las llame.

Reglas, por turno:
1. Las asignaciones bloqueadas se conservan tal cual.
2. Las calles libres (de 1 a `calles`, salvo las bloqueadas) se ocupan en orden con
   los cronos disponibles en ese turno que no estén ya en una calle bloqueada.
3. Orden de los candidatos: primero los disponibles en todos los turnos de la
   competición (menos desplazamientos), luego por distancia a la sede, luego nombre.
4. Si faltan cronos, las calles restantes quedan vacías y se cuentan.
"""

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .geo import haversine
from .texto import normalizar


Celda = tuple[int, bool]  # (crono_id, bloqueada)
Cuadrante = dict[int, dict[int, Celda]]  # turno_id -> {calle: celda}; sin clave = vacía


@dataclass(frozen=True)
class Crono:
    """Candidato: crono activo con la distancia de su municipio a la sede."""

    id: int
    nombre: str
    km: float
    disponible_en: frozenset[int]  # turnos con disponible = 1


@dataclass(frozen=True)
class PropuestaTurno:
    turno_id: int
    calles: dict[int, int]  # calle -> crono_id; bloqueadas incluidas, vacías no
    bloqueadas: frozenset[int]  # calles conservadas por estar bloqueadas
    vacias: tuple[int, ...]  # calles que se quedan sin crono


@dataclass(frozen=True)
class Propuesta:
    turnos: tuple[PropuestaTurno, ...]

    @property
    def calles_vacias(self) -> int:
        return sum(len(t.vacias) for t in self.turnos)


def calcular(
    calles: int,
    turnos: Sequence[int],
    cronos: Iterable[Crono],
    bloqueadas: Mapping[int, Mapping[int, int]] | None = None,
) -> Propuesta:
    """Reparte los cronos por las calles de cada turno.

    `cronos` debe traer solo cronos activos. `bloqueadas` es turno_id -> {calle: crono_id}.
    """
    bloqueadas = bloqueadas or {}
    todos = frozenset(turnos)
    ordenados = sorted(
        cronos,
        key=lambda c: (not todos <= c.disponible_en, c.km, normalizar(c.nombre), c.id),
    )

    resultado = []
    for turno_id in turnos:
        fijas = dict(bloqueadas.get(turno_id, {}))
        ya_asignados = set(fijas.values())
        libres = [calle for calle in range(1, calles + 1) if calle not in fijas]
        candidatos = [
            c.id for c in ordenados if turno_id in c.disponible_en and c.id not in ya_asignados
        ]
        asignadas = dict(zip(libres, candidatos))
        resultado.append(
            PropuestaTurno(
                turno_id=turno_id,
                calles=dict(sorted({**fijas, **asignadas}.items())),
                bloqueadas=frozenset(fijas),
                vacias=tuple(libres[len(asignadas):]),
            )
        )
    return Propuesta(tuple(resultado))


def proponer_asignacion(db: sqlite3.Connection, competicion_id: int) -> Propuesta:
    """Calcula la propuesta para una competición con los datos de la base, sin escribir.

    Lanza LookupError si la competición no existe.
    """
    sede = db.execute(
        """SELECT s.lat, s.lon, s.calles
           FROM competiciones c JOIN sedes s ON s.id = c.sede_id
           WHERE c.id = ?""",
        (competicion_id,),
    ).fetchone()
    if sede is None:
        raise LookupError(f"No existe la competición {competicion_id}")

    turnos = [
        f[0]
        for f in db.execute(
            "SELECT id FROM turnos WHERE competicion_id = ? ORDER BY fecha, momento",
            (competicion_id,),
        )
    ]

    datos: dict[int, tuple[str, float, set[int]]] = {}
    for f in db.execute(
        """SELECT c.id, c.nombre, m.lat, m.lon, d.turno_id
           FROM disponibilidad d
           JOIN turnos t ON t.id = d.turno_id
           JOIN cronos c ON c.id = d.crono_id
           JOIN municipios m ON m.id = c.municipio_id
           WHERE t.competicion_id = ? AND d.disponible = 1 AND c.activo = 1""",
        (competicion_id,),
    ):
        crono_id, nombre, lat, lon, turno_id = f
        if crono_id not in datos:
            datos[crono_id] = (nombre, haversine(lat, lon, sede[0], sede[1]), set())
        datos[crono_id][2].add(turno_id)
    cronos = [
        Crono(id_, nombre, km, frozenset(disp)) for id_, (nombre, km, disp) in datos.items()
    ]

    bloqueadas: dict[int, dict[int, int]] = {}
    for turno_id, calle, crono_id in db.execute(
        """SELECT a.turno_id, a.calle, a.crono_id
           FROM asignaciones a JOIN turnos t ON t.id = a.turno_id
           WHERE t.competicion_id = ? AND a.bloqueada = 1""",
        (competicion_id,),
    ):
        bloqueadas.setdefault(turno_id, {})[calle] = crono_id

    return calcular(sede[2], turnos, cronos, bloqueadas)


def aplicar(db: sqlite3.Connection, propuesta: Propuesta) -> None:
    """Sustituye las asignaciones no bloqueadas de cada turno por las de la propuesta."""
    for turno in propuesta.turnos:
        db.execute(
            "DELETE FROM asignaciones WHERE turno_id = ? AND bloqueada = 0", (turno.turno_id,)
        )
        db.executemany(
            "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, ?, ?, 0)",
            [
                (turno.turno_id, calle, crono_id)
                for calle, crono_id in turno.calles.items()
                if calle not in turno.bloqueadas
            ],
        )


def leer_cuadrante(db: sqlite3.Connection, competicion_id: int) -> Cuadrante:
    """Asignaciones guardadas de la competición. Los turnos sin ninguna no aparecen."""
    cuadrante: Cuadrante = {}
    for turno_id, calle, crono_id, bloqueada in db.execute(
        """SELECT a.turno_id, a.calle, a.crono_id, a.bloqueada
           FROM asignaciones a JOIN turnos t ON t.id = a.turno_id
           WHERE t.competicion_id = ?""",
        (competicion_id,),
    ):
        cuadrante.setdefault(turno_id, {})[calle] = (crono_id, bool(bloqueada))
    return cuadrante


def guardar_turnos(db: sqlite3.Connection, cambios: Cuadrante) -> None:
    """Deja cada turno de `cambios` exactamente como dice (bloqueadas incluidas)."""
    for turno_id, celdas in cambios.items():
        db.execute("DELETE FROM asignaciones WHERE turno_id = ?", (turno_id,))
        db.executemany(
            "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, ?, ?, ?)",
            [(turno_id, calle, crono_id, int(b)) for calle, (crono_id, b) in sorted(celdas.items())],
        )


def codificar_turno(celdas: Mapping[int, Celda], calles: int) -> str:
    """Un turno del cuadrante como texto, para detectar cambios: «12*,,7» (* = bloqueada)."""
    return ",".join(
        f"{celdas[c][0]}{'*' if celdas[c][1] else ''}" if c in celdas else ""
        for c in range(1, calles + 1)
    )
