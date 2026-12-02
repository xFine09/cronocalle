from datetime import date, timedelta

import pytest

from app.validacion import MAX_DIAS

NUEVA = "/admin/competiciones/nueva"
SABADO, DOMINGO, LUNES = "2027-01-16", "2027-01-17", "2027-01-18"


@pytest.fixture
def datos(sede):
    """Sábado mañana y tarde, domingo solo mañana."""
    return {
        "nombre": "Trofeo de Invierno",
        "sede_id": str(sede),
        "num_dias": "2",
        "dia1_fecha": SABADO,
        "dia1_manana": "1",
        "dia1_tarde": "1",
        "dia2_fecha": DOMINGO,
        "dia2_manana": "1",
    }


def turnos(db):
    filas = db.execute("SELECT fecha, momento FROM turnos ORDER BY fecha, momento")
    return [tuple(f) for f in filas]


def ids(db):
    filas = db.execute("SELECT id, fecha, momento FROM turnos")
    return {(f["fecha"], f["momento"]): f["id"] for f in filas}


def contar(db, tabla):
    return db.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]


def con_datos(db, tabla):
    filas = db.execute(f"SELECT turno_id FROM {tabla} ORDER BY turno_id")
    return [f[0] for f in filas]


def sin(datos, *claves):
    return {k: v for k, v in datos.items() if k not in claves}


@pytest.fixture
def creada(admin, db, datos, crono):
    """La competición de `datos`, con respuesta y asignación (calle 6) en cada turno.

    Devuelve (url de edición, datos tal como los envía el formulario de edición).
    """
    assert admin.post(NUEVA, datos).status_code == 302
    id_ = db.execute("SELECT id FROM competiciones").fetchone()[0]
    por_turno = ids(db)
    for turno in por_turno.values():
        db.execute(
            "INSERT INTO disponibilidad (crono_id, turno_id, disponible) VALUES (?, ?, 1)",
            (crono, turno),
        )
        db.execute(
            "INSERT INTO asignaciones (turno_id, calle, crono_id, bloqueada) VALUES (?, 6, ?, 1)",
            (turno, crono),
        )
    edicion = {
        **datos,
        "dia1_manana_id": por_turno[SABADO, "manana"],
        "dia1_tarde_id": por_turno[SABADO, "tarde"],
        "dia2_manana_id": por_turno[DOMINGO, "manana"],
    }
    return f"/admin/competiciones/{id_}/editar", edicion


def nueva_sede(db, calles):
    return db.execute(
        "INSERT INTO sedes (nombre, lat, lon, calles) VALUES (?, 36.5, -6.2, ?)",
        (f"Sede de {calles}", calles),
    ).lastrowid


def test_crear_de_varios_dias(admin, db, datos):
    assert admin.post(NUEVA, datos).status_code == 302
    assert turnos(db) == [(SABADO, "manana"), (SABADO, "tarde"), (DOMINGO, "manana")]
    texto = admin.get("/admin/competiciones/").text
    assert "16/01/2027</time> · Mañana y tarde" in texto
    assert "17/01/2027</time> · Mañana<" in texto


@pytest.mark.parametrize("momento", ["manana", "tarde"])
def test_crear_con_un_solo_turno(admin, db, sede, momento):
    datos = {"nombre": "Control", "sede_id": sede, "dia1_fecha": SABADO, f"dia1_{momento}": "1"}
    assert admin.post(NUEVA, datos).status_code == 302
    assert turnos(db) == [(SABADO, momento)]


def test_las_filas_en_blanco_se_ignoran(admin, db, datos):
    assert admin.post(NUEVA, {**datos, "num_dias": "4"}).status_code == 302
    assert contar(db, "turnos") == 3


@pytest.mark.parametrize(
    "cambios, error",
    [
        ({"nombre": ""}, "nombre"),
        ({"sede_id": ""}, "sede_id"),
        ({"sede_id": "999"}, "sede_id"),
        ({"dia1_fecha": ""}, "dia1_fecha"),
        ({"dia1_fecha": "2027-02-30"}, "dia1_fecha"),
        ({"dia1_fecha": "20270116"}, "dia1_fecha"),
        ({"dia1_fecha": "0027-01-16"}, "dia1_fecha"),
        ({"dia2_fecha": SABADO}, "dia2_fecha"),
        ({"dia2_manana": ""}, "dia2_turnos"),
    ],
)
def test_datos_no_validos(admin, db, datos, cambios, error):
    respuesta = admin.post(NUEVA, {**datos, **cambios})
    assert f'id="error-{error}"' in respuesta.text
    assert contar(db, "competiciones") == 0


def test_sin_ningun_turno(admin, db, sede):
    respuesta = admin.post(NUEVA, {"nombre": "Control", "sede_id": sede})
    assert "al menos un turno" in respuesta.text
    assert contar(db, "competiciones") == 0


def test_anadir_otro_dia_no_guarda(admin, db, datos):
    respuesta = admin.post(NUEVA, {**datos, "accion": "anadir_dia"})
    assert respuesta.status_code == 200
    assert 'name="dia3_fecha"' in respuesta.text
    assert f'value="{DOMINGO}"' in respuesta.text
    assert contar(db, "competiciones") == 0


def test_no_se_pasa_del_maximo_de_dias(admin, datos):
    respuesta = admin.post(NUEVA, {**datos, "num_dias": "999", "accion": "anadir_dia"})
    assert f'name="dia{MAX_DIAS}_fecha"' in respuesta.text
    assert f'name="dia{MAX_DIAS + 1}_fecha"' not in respuesta.text
    assert 'value="anadir_dia"' not in respuesta.text


def test_formulario_de_edicion_precargado(admin, creada):
    url, datos = creada
    texto = admin.get(url).text
    assert 'value="Trofeo de Invierno"' in texto
    assert 'name="num_dias" value="2"' in texto
    for campo in ("dia1_manana_id", "dia1_tarde_id", "dia2_manana_id"):
        assert f'name="{campo}" value="{datos[campo]}"' in texto
    assert 'name="dia2_tarde_id" value=""' in texto
    assert texto.count("checked") == 3


def test_guardar_sin_cambios_conserva_todo(admin, db, creada):
    url, datos = creada
    antes = ids(db)
    assert admin.post(url, datos).status_code == 302
    assert ids(db) == antes
    assert contar(db, "disponibilidad") == 3
    assert contar(db, "asignaciones") == 3


def test_quitar_un_turno_limpia_sus_datos(admin, db, creada):
    url, datos = creada
    respuesta = admin.post(url, sin(datos, "dia1_tarde"), follow_redirects=True)
    assert "turno de tarde del 16/01/2027" in respuesta.text
    assert "asignaciones: 1; respuestas de disponibilidad: 1" in respuesta.text
    assert turnos(db) == [(SABADO, "manana"), (DOMINGO, "manana")]
    quedan = sorted([datos["dia1_manana_id"], datos["dia2_manana_id"]])
    assert con_datos(db, "disponibilidad") == quedan
    assert con_datos(db, "asignaciones") == quedan


@pytest.mark.parametrize("fecha", [DOMINGO, ""])
def test_quitar_un_dia(admin, db, creada, fecha):
    url, datos = creada
    envio = {**sin(datos, "dia2_manana"), "dia2_fecha": fecha}
    assert admin.post(url, envio).status_code == 302
    assert turnos(db) == [(SABADO, "manana"), (SABADO, "tarde")]
    assert contar(db, "disponibilidad") == 2


def test_no_se_pueden_quitar_todos_los_turnos(admin, db, creada):
    url, datos = creada
    envio = sin(datos, "dia1_manana", "dia1_tarde", "dia2_manana")
    assert "al menos un turno" in admin.post(url, envio).text
    assert contar(db, "turnos") == 3


def test_vaciar_la_fecha_de_un_dia_marcado_es_error(admin, db, creada):
    url, datos = creada
    respuesta = admin.post(url, {**datos, "dia2_fecha": ""})
    assert 'id="error-dia2_fecha"' in respuesta.text
    assert contar(db, "turnos") == 3


@pytest.mark.parametrize(
    "primera, segunda",
    [
        (DOMINGO, LUNES),  # correr un día: el sábado ocupa la fecha que deja el domingo
        (DOMINGO, SABADO),  # intercambiar
    ],
)
def test_cambiar_fechas_conserva_los_datos(admin, db, creada, primera, segunda):
    url, datos = creada
    envio = {**datos, "dia1_fecha": primera, "dia2_fecha": segunda}
    assert admin.post(url, envio).status_code == 302
    assert ids(db) == {
        (primera, "manana"): datos["dia1_manana_id"],
        (primera, "tarde"): datos["dia1_tarde_id"],
        (segunda, "manana"): datos["dia2_manana_id"],
    }
    assert contar(db, "disponibilidad") == 3
    assert contar(db, "asignaciones") == 3


def test_anadir_turno_y_dia(admin, db, creada):
    url, datos = creada
    envio = {**datos, "num_dias": "3", "dia2_tarde": "1", "dia3_fecha": LUNES, "dia3_tarde": "1"}
    assert admin.post(url, envio).status_code == 302
    assert turnos(db)[-3:] == [(DOMINGO, "manana"), (DOMINGO, "tarde"), (LUNES, "tarde")]
    assert contar(db, "disponibilidad") == 3


def test_sustituir_un_dia_en_la_misma_fecha_crea_turnos_nuevos(admin, db, creada):
    url, datos = creada
    envio = {
        **sin(datos, "dia2_manana"),
        "num_dias": "3",
        "dia3_fecha": DOMINGO,
        "dia3_manana": "1",
    }
    assert admin.post(url, envio).status_code == 302
    assert contar(db, "turnos") == 3
    assert ids(db)[DOMINGO, "manana"] != datos["dia2_manana_id"]
    assert contar(db, "disponibilidad") == 2


def test_reenviar_el_formulario_no_borra_mas(admin, db, creada):
    url, datos = creada
    envio = sin(datos, "dia1_manana")
    assert admin.post(url, envio).status_code == 302
    antes = ids(db)
    respuesta = admin.post(url, envio)
    assert "han cambiado" in respuesta.text
    assert ids(db) == antes
    # El formulario devuelto refleja lo guardado y ya se puede enviar.
    assert 'name="dia1_manana_id" value=""' in respuesta.text
    assert f'name="dia1_tarde_id" value="{datos["dia1_tarde_id"]}"' in respuesta.text
    assert respuesta.text.count("checked") == 2


@pytest.mark.parametrize("calles, quedan", [(8, 3), (6, 3), (5, 0)])
def test_cambiar_de_sede(admin, db, creada, calles, quedan):
    url, datos = creada
    otra = nueva_sede(db, calles)
    assert admin.post(url, {**datos, "sede_id": str(otra)}).status_code == 302
    assert contar(db, "asignaciones") == quedan
    assert contar(db, "disponibilidad") == 3


def test_cambiar_de_sede_no_toca_otras_competiciones(admin, db, creada, datos, crono):
    url, edicion = creada
    antes = set(ids(db).values())
    admin.post(NUEVA, {"nombre": "Otra", "sede_id": datos["sede_id"],
                       "dia1_fecha": LUNES, "dia1_manana": "1"})
    ajeno = (set(ids(db).values()) - antes).pop()
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id) VALUES (?, 6, ?)", (ajeno, crono)
    )
    admin.post(url, {**edicion, "sede_id": str(nueva_sede(db, 4))})
    assert con_datos(db, "asignaciones") == [ajeno]


def test_con_errores_no_se_borra_nada(admin, db, creada):
    url, datos = creada
    admin.post(url, {**sin(datos, "dia1_tarde"), "nombre": ""})
    assert contar(db, "turnos") == 3
    assert contar(db, "asignaciones") == 3


def test_borrar(admin, db, creada):
    url = creada[0].replace("editar", "borrar")
    assert "no se puede deshacer" in admin.get(url).text
    assert contar(db, "competiciones") == 1
    assert admin.post(url).status_code == 302
    for tabla in ("competiciones", "turnos", "disponibilidad", "asignaciones"):
        assert contar(db, tabla) == 0


def test_listado_con_las_proximas_primero(admin, db, sede):
    hoy = date.today()
    # (nombre, días respecto a hoy en que se celebra)
    for nombre, dias in [
        ("Antigua", [-30]),
        ("Lejana", [30]),
        ("Terminada ayer", [-40, -1]),
        ("Hoy", [0]),
        ("En curso", [-2, 5]),
        ("Pronto", [3]),
    ]:
        id_ = db.execute(
            "INSERT INTO competiciones (nombre, sede_id) VALUES (?, ?)", (nombre, sede)
        ).lastrowid
        for dia in dias:
            db.execute(
                "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, ?, 'tarde')",
                (id_, (hoy + timedelta(days=dia)).isoformat()),
            )
    texto = admin.get("/admin/competiciones/").text
    orden = ["En curso", "Hoy", "Pronto", "Lejana", "Terminada ayer", "Antigua"]
    posiciones = [texto.index(f">{n}</a></td>") for n in orden]
    assert posiciones == sorted(posiciones)
    assert texto.index(">Lejana</a></td>") < texto.index("Pasadas")
    assert texto.index("Pasadas") < texto.index(">Terminada ayer</a></td>")


def test_inexistente(admin):
    assert admin.get("/admin/competiciones/999/editar").status_code == 404
    assert admin.get("/admin/competiciones/999/borrar").status_code == 404


def publicada(db, id_):
    return db.execute("SELECT publicada FROM competiciones WHERE id = ?", (id_,)).fetchone()[0]


def test_publicar_y_retirar(admin, db, creada):
    id_ = db.execute("SELECT id FROM competiciones").fetchone()[0]
    url = f"/admin/competiciones/{id_}/publicar"
    assert publicada(db, id_) == 0
    assert "Sin publicar" in admin.get("/admin/competiciones/").text

    respuesta = admin.post(url, {"publicada": "1"}, follow_redirects=True)
    assert publicada(db, id_) == 1
    assert "publicada: los cronos ya ven sus calles" in respuesta.text
    assert "Retirar" in respuesta.text

    admin.post(url, {"publicada": "1"})  # repetir no la retira
    assert publicada(db, id_) == 1

    admin.post(url, {"publicada": "0"})
    assert publicada(db, id_) == 0


def test_publicar_visible_en_el_portal(admin, anonimo, db, sede, crono):
    from tests.test_portal import asignar, nueva_competicion

    id_, turnos = nueva_competicion(db, sede)
    asignar(db, turnos[3, "manana"], crono, 4)
    assert "calle 4" not in anonimo.get("/c/token-inicial").text
    admin.post(f"/admin/competiciones/{id_}/publicar", {"publicada": "1"})
    assert "calle 4" in anonimo.get("/c/token-inicial").text
    admin.post(f"/admin/competiciones/{id_}/publicar", {"publicada": "0"})
    assert "calle 4" not in anonimo.get("/c/token-inicial").text


@pytest.mark.parametrize("valor", [None, "", "2", "si"])
def test_publicar_valor_invalido(admin, db, creada, valor):
    id_ = db.execute("SELECT id FROM competiciones").fetchone()[0]
    datos = {} if valor is None else {"publicada": valor}
    assert admin.post(f"/admin/competiciones/{id_}/publicar", datos).status_code == 400
    assert publicada(db, id_) == 0


def test_publicar_exige_sesion_y_csrf(admin, anonimo, db, creada):
    id_ = db.execute("SELECT id FROM competiciones").fetchone()[0]
    url = f"/admin/competiciones/{id_}/publicar"
    assert anonimo.post(url, {"publicada": "1"}).status_code == 302
    assert admin.http.post(url, data={"publicada": "1"}).status_code == 400
    assert admin.post("/admin/competiciones/999/publicar", {"publicada": "1"}).status_code == 404
    assert publicada(db, id_) == 0
