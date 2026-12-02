import pytest

from app.asignacion import Crono, calcular, proponer_asignacion

T1, T2 = 101, 102


def crono(id_, km, *turnos, nombre=None):
    return Crono(id_, nombre or f"Crono {id_}", km, frozenset(turnos))


def sin_repetidos(propuesta):
    for turno in propuesta.turnos:
        assert len(set(turno.calles.values())) == len(turno.calles), turno


# --- calcular (pura) -------------------------------------------------------


def test_ordena_por_distancia():
    propuesta = calcular(3, [T1], [crono(1, 30, T1), crono(2, 5, T1), crono(3, 12, T1)])
    assert propuesta.turnos[0].calles == {1: 2, 2: 3, 3: 1}
    assert propuesta.calles_vacias == 0


def test_pocos_disponibles_deja_calles_vacias_y_las_cuenta():
    propuesta = calcular(4, [T1], [crono(1, 10, T1), crono(2, 3, T1)])
    turno = propuesta.turnos[0]
    assert turno.calles == {1: 2, 2: 1}
    assert turno.vacias == (3, 4)
    assert propuesta.calles_vacias == 2


def test_sin_disponibles_todas_vacias():
    propuesta = calcular(2, [T1, T2], [])
    assert [t.vacias for t in propuesta.turnos] == [(1, 2), (1, 2)]
    assert propuesta.calles_vacias == 4


def test_empate_de_distancia_desempata_por_nombre_sin_tildes():
    cronos = [
        crono(1, 8, T1, nombre="beatriz Gil"),
        crono(2, 8, T1, nombre="Álvaro Ruiz"),  # «Á» iría tras «b» comparando a pelo
        crono(3, 2, T1, nombre="Zoe Paz"),
    ]
    assert calcular(3, [T1], cronos).turnos[0].calles == {1: 3, 2: 2, 3: 1}


def test_empate_total_desempata_por_id():
    cronos = [crono(7, 8, T1, nombre="Ana"), crono(4, 8, T1, nombre="Ana")]
    assert calcular(2, [T1], cronos).turnos[0].calles == {1: 4, 2: 7}


def test_respeta_las_calles_bloqueadas():
    cronos = [crono(1, 1, T1), crono(2, 2, T1), crono(3, 3, T1), crono(9, 50, T1)]
    propuesta = calcular(3, [T1], cronos, {T1: {2: 9}})
    turno = propuesta.turnos[0]
    assert turno.calles == {1: 1, 2: 9, 3: 2}
    assert turno.bloqueadas == {2}
    sin_repetidos(propuesta)


def test_crono_bloqueado_no_ocupa_otra_calle_del_mismo_turno():
    # El 1 es el más cercano, pero ya está bloqueado en la calle 3.
    cronos = [crono(1, 1, T1), crono(2, 5, T1)]
    propuesta = calcular(3, [T1], cronos, {T1: {3: 1}})
    assert propuesta.turnos[0].calles == {1: 2, 3: 1}
    assert propuesta.turnos[0].vacias == (2,)
    sin_repetidos(propuesta)


def test_bloqueada_de_un_turno_no_afecta_a_otro():
    cronos = [crono(1, 1, T1, T2), crono(2, 5, T1, T2)]
    propuesta = calcular(2, [T1, T2], cronos, {T1: {2: 1}})
    assert propuesta.turnos[0].calles == {1: 2, 2: 1}
    assert propuesta.turnos[1].calles == {1: 1, 2: 2}


def test_todas_bloqueadas_no_cambia_nada():
    propuesta = calcular(2, [T1], [crono(1, 1, T1)], {T1: {1: 5, 2: 6}})
    assert propuesta.turnos[0].calles == {1: 5, 2: 6}
    assert propuesta.calles_vacias == 0


def test_dos_turnos_con_crono_disponible_solo_en_uno():
    cronos = [crono(1, 1, T1), crono(2, 10, T1, T2)]
    t1, t2 = calcular(2, [T1, T2], cronos).turnos
    # El 2 va primero en T1 aunque esté más lejos: está en los dos turnos.
    assert t1.calles == {1: 2, 2: 1}
    assert t2.calles == {1: 2}
    assert t2.vacias == (2,)


def test_prioriza_a_los_disponibles_en_todos_los_turnos():
    # Dos calles, tres candidatos en T1: el 3 (lejos, pero en ambos turnos) desplaza al 2.
    cronos = [crono(1, 1, T1, T2), crono(2, 2, T1), crono(3, 40, T1, T2)]
    t1, t2 = calcular(2, [T1, T2], cronos).turnos
    assert t1.calles == {1: 1, 2: 3}
    assert t2.calles == {1: 1, 2: 3}


def test_entre_los_parciales_manda_la_distancia():
    cronos = [crono(1, 20, T1), crono(2, 4, T1), crono(3, 9, T1, T2)]
    t1, _ = calcular(3, [T1, T2], cronos).turnos
    assert t1.calles == {1: 3, 2: 2, 3: 1}


def test_turnos_en_el_orden_recibido():
    propuesta = calcular(1, [T2, T1], [])
    assert [t.turno_id for t in propuesta.turnos] == [T2, T1]


# --- proponer_asignacion (lee la base) -------------------------------------


@pytest.fixture
def escenario(db):
    """Sede en Cádiz con 3 calles y dos turnos; municipios a distintas distancias."""
    ids = {}
    for nombre, lat, lon in [
        ("Cádiz", 36.5271, -6.2886),
        ("San Fernando", 36.4659, -6.1965),
        ("Jerez", 36.6866, -6.1372),
        ("Algeciras", 36.1408, -5.4562),
    ]:
        ids[nombre] = db.execute(
            "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)", (nombre, lat, lon)
        ).lastrowid
    sede = db.execute(
        "INSERT INTO sedes (nombre, lat, lon, calles) VALUES ('Piscina Cádiz', 36.5271, -6.2886, 3)"
    ).lastrowid
    comp = db.execute(
        "INSERT INTO competiciones (nombre, sede_id) VALUES ('Trofeo', ?)", (sede,)
    ).lastrowid
    tarde = db.execute(
        "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, '2027-01-16', 'tarde')",
        (comp,),
    ).lastrowid
    manana = db.execute(
        "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, '2027-01-16', 'manana')",
        (comp,),
    ).lastrowid

    def alta(nombre, municipio, activo=1):
        return db.execute(
            "INSERT INTO cronos (nombre, email, municipio_id, activo, token) VALUES (?, ?, ?, ?, ?)",
            (nombre, f"{nombre.lower()}@example.com", ids[municipio], activo, f"tk-{nombre}"),
        ).lastrowid

    return {"db": db, "comp": comp, "manana": manana, "tarde": tarde, "alta": alta}


def disponible(db, crono_id, turno_id, valor=1):
    db.execute(
        "INSERT INTO disponibilidad (crono_id, turno_id, disponible) VALUES (?, ?, ?)",
        (crono_id, turno_id, valor),
    )


def test_proponer_desde_la_base(escenario):
    db, alta = escenario["db"], escenario["alta"]
    manana, tarde = escenario["manana"], escenario["tarde"]
    jerez = alta("Jerez", "Jerez")
    algeciras = alta("Algeciras", "Algeciras")
    sanfer = alta("SanFer", "San Fernando")
    inactivo = alta("Inactivo", "Cádiz", activo=0)
    dice_no = alta("DiceNo", "Cádiz")
    alta("SinRespuesta", "Cádiz")
    for c in (jerez, algeciras, inactivo):
        disponible(db, c, manana)
        disponible(db, c, tarde)
    disponible(db, sanfer, manana)
    disponible(db, dice_no, manana, 0)
    disponible(db, dice_no, tarde, 0)

    propuesta = proponer_asignacion(db, escenario["comp"])

    m, t = propuesta.turnos  # mañana antes que tarde
    assert (m.turno_id, t.turno_id) == (manana, tarde)
    # Jerez (≈18 km) y Algeciras (≈76 km) están en ambos turnos; San Fernando (≈10 km), solo mañana.
    assert m.calles == {1: jerez, 2: algeciras, 3: sanfer}
    assert t.calles == {1: jerez, 2: algeciras}
    assert t.vacias == (3,)
    assert propuesta.calles_vacias == 1


def test_proponer_respeta_bloqueadas_e_ignora_las_no_bloqueadas(escenario):
    db, alta, manana = escenario["db"], escenario["alta"], escenario["manana"]
    jerez = alta("Jerez", "Jerez")
    algeciras = alta("Algeciras", "Algeciras")
    disponible(db, jerez, manana)
    disponible(db, algeciras, manana)
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, 3, ?, 1)",
        (manana, algeciras),
    )
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, 1, ?, 0)",
        (manana, jerez),
    )

    m, _ = proponer_asignacion(db, escenario["comp"]).turnos
    assert m.calles == {1: jerez, 3: algeciras}
    assert m.bloqueadas == {3}
    assert m.vacias == (2,)


def test_proponer_no_escribe(escenario):
    db, alta, manana = escenario["db"], escenario["alta"], escenario["manana"]
    disponible(db, alta("Jerez", "Jerez"), manana)
    proponer_asignacion(db, escenario["comp"])
    assert db.execute("SELECT count(*) FROM asignaciones").fetchone()[0] == 0


def test_proponer_competicion_inexistente(db):
    with pytest.raises(LookupError):
        proponer_asignacion(db, 999)
