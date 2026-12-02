from datetime import date, timedelta

import pytest


def en(dias: int) -> str:
    return (date.today() + timedelta(days=dias)).isoformat()


def nueva_competicion(db, sede, nombre="Trofeo", publicada=0, dias=(3,), momentos=("manana", "tarde")):
    """Competición con un turno por día y momento. Devuelve (id, {(dias, momento): turno_id})."""
    id_ = db.execute(
        "INSERT INTO competiciones (nombre, sede_id, publicada) VALUES (?, ?, ?)",
        (nombre, sede, publicada),
    ).lastrowid
    turnos = {}
    for d in dias:
        for momento in momentos:
            turnos[d, momento] = db.execute(
                "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, ?, ?)",
                (id_, en(d), momento),
            ).lastrowid
    return id_, turnos


def respuestas(db, crono):
    filas = db.execute(
        "SELECT turno_id, disponible FROM disponibilidad WHERE crono_id = ?", (crono,)
    )
    return {f["turno_id"]: f["disponible"] for f in filas}


@pytest.fixture
def url(crono):
    return "/c/token-inicial"


@pytest.fixture
def competicion(db, sede):
    return nueva_competicion(db, sede)


def test_token_desconocido(anonimo):
    respuesta = anonimo.get("/c/no-existe")
    assert respuesta.status_code == 404
    assert "No encontrado" in respuesta.text


def test_no_hace_falta_sesion_de_administrador(anonimo, url):
    assert anonimo.get(url).status_code == 200


def test_saluda_y_muestra_su_municipio(anonimo, url):
    html = anonimo.get(url).text
    assert "Hola, Ana Prueba" in html
    assert "Écija" in html


def test_la_pagina_no_se_cachea_ni_filtra_el_token(anonimo, url):
    cabeceras = anonimo.get(url).headers
    assert cabeceras["Cache-Control"] == "no-store"
    assert cabeceras["Referrer-Policy"] == "no-referrer"
    assert "noindex" in cabeceras["X-Robots-Tag"]


def test_no_muestra_el_menu_de_administrador(admin, url, crono):
    html = admin.get(url).text
    assert "Cronometradores" not in html
    assert "Cerrar sesión" not in html


def test_solo_competiciones_futuras(anonimo, db, sede, url):
    nueva_competicion(db, sede, "Futura", dias=(3,))
    nueva_competicion(db, sede, "Pasada", dias=(-3,))
    en_curso, turnos = nueva_competicion(db, sede, "En curso", dias=(-1, 2), momentos=("manana",))
    html = anonimo.get(url).text
    assert "Futura" in html
    assert "Pasada" not in html
    assert "En curso" in html
    # De la competición en curso solo se pueden responder los días que quedan.
    assert f'name="t{turnos[2, "manana"]}"' in html
    assert f'name="t{turnos[-1, "manana"]}"' not in html


def test_sin_competiciones(anonimo, url):
    assert "No hay competiciones próximas" in anonimo.get(url).text


def test_muestra_la_respuesta_guardada(anonimo, db, crono, competicion, url):
    _, turnos = competicion
    db.execute(
        "INSERT INTO disponibilidad VALUES (?, ?, 1)", (crono, turnos[3, "manana"])
    )
    db.execute(
        "INSERT INTO disponibilidad VALUES (?, ?, 0)", (crono, turnos[3, "tarde"])
    )
    html = anonimo.get(url).text
    assert f'name="t{turnos[3, "manana"]}" value="1" checked' in html
    assert f'name="t{turnos[3, "tarde"]}" value="0" checked' in html
    assert "Sin responder" not in html


def test_marca_los_turnos_sin_responder(anonimo, competicion, url):
    assert "Sin responder" in anonimo.get(url).text


# --- responder -------------------------------------------------------------------------


def test_responder_guarda_y_actualiza(anonimo, db, crono, competicion, url):
    id_, turnos = competicion
    manana, tarde = turnos[3, "manana"], turnos[3, "tarde"]
    datos = {"competicion_id": id_, f"t{manana}": "1", f"t{tarde}": "0"}
    respuesta = anonimo.post(f"{url}/disponibilidad", datos)
    assert respuesta.status_code == 302
    assert respuesta.headers["Location"].endswith(f"{url}#competicion-{id_}")
    assert respuestas(db, crono) == {manana: 1, tarde: 0}

    anonimo.post(f"{url}/disponibilidad", {"competicion_id": id_, f"t{tarde}": "1"})
    assert respuestas(db, crono) == {manana: 1, tarde: 1}  # el turno sin campo no se toca


def test_responder_no_toca_a_otros_cronos(anonimo, db, crono, municipio, competicion, url):
    id_, turnos = competicion
    otro = db.execute(
        "INSERT INTO cronos (nombre, email, municipio_id, token) VALUES ('Luis', 'l@example.com', ?, 'otro')",
        (municipio,),
    ).lastrowid
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 0)", (otro, turnos[3, "manana"]))
    anonimo.post(f"{url}/disponibilidad", {"competicion_id": id_, f"t{turnos[3, 'manana']}": "1"})
    assert respuestas(db, otro) == {turnos[3, "manana"]: 0}


def test_responder_ignora_turnos_de_otra_competicion(anonimo, db, sede, crono, competicion, url):
    id_, turnos = competicion
    _, ajenos = nueva_competicion(db, sede, "Otra", dias=(5,))
    anonimo.post(
        f"{url}/disponibilidad",
        {"competicion_id": id_, f"t{turnos[3, 'manana']}": "1", f"t{ajenos[5, 'manana']}": "1"},
    )
    assert respuestas(db, crono) == {turnos[3, "manana"]: 1}


def test_no_se_responde_a_dias_pasados(anonimo, db, sede, crono, url):
    id_, turnos = nueva_competicion(db, sede, "En curso", dias=(-1, 2), momentos=("manana",))
    anonimo.post(
        f"{url}/disponibilidad",
        {"competicion_id": id_, f"t{turnos[-1, 'manana']}": "1", f"t{turnos[2, 'manana']}": "1"},
    )
    assert respuestas(db, crono) == {turnos[2, "manana"]: 1}


def test_no_se_responde_a_una_competicion_pasada(anonimo, db, sede, crono, url):
    id_, turnos = nueva_competicion(db, sede, "Pasada", dias=(-3,))
    respuesta = anonimo.post(f"{url}/disponibilidad", {"competicion_id": id_, f"t{turnos[-3, 'manana']}": "1"})
    assert respuesta.status_code == 404
    assert respuestas(db, crono) == {}


@pytest.mark.parametrize("id_", ["", "abc", "999", "0", "-1", "99999999999999999999999"])
def test_competicion_invalida(anonimo, crono, competicion, url, id_):
    respuesta = anonimo.post(f"{url}/disponibilidad", {"competicion_id": id_})
    assert respuesta.status_code in (400, 404)


def test_valor_invalido_no_guarda_nada(anonimo, db, crono, competicion, url):
    id_, turnos = competicion
    respuesta = anonimo.post(
        f"{url}/disponibilidad",
        {"competicion_id": id_, f"t{turnos[3, 'manana']}": "1", f"t{turnos[3, 'tarde']}": "quizá"},
        follow_redirects=True,
    )
    assert "Alguna respuesta no es válida" in respuesta.text
    assert respuestas(db, crono) == {}


def test_enviar_sin_elegir_nada(anonimo, db, crono, competicion, url):
    respuesta = anonimo.post(
        f"{url}/disponibilidad", {"competicion_id": competicion[0]}, follow_redirects=True
    )
    assert "No has elegido ninguna respuesta" in respuesta.text
    assert respuestas(db, crono) == {}


def test_responder_con_token_desconocido(anonimo, db, crono, competicion):
    id_, turnos = competicion
    respuesta = anonimo.post(
        "/c/falso/disponibilidad", {"competicion_id": id_, f"t{turnos[3, 'manana']}": "1"}
    )
    assert respuesta.status_code == 404
    assert respuestas(db, crono) == {}


def test_los_post_exigen_csrf(anonimo, db, crono, competicion, url):
    id_, turnos = competicion
    anonimo.get(url)
    datos = {"competicion_id": id_, f"t{turnos[3, 'manana']}": "1"}
    assert anonimo.http.post(f"{url}/disponibilidad", data=datos).status_code == 400
    assert anonimo.http.post(f"{url}/municipio", data={"municipio_id": "1"}).status_code == 400
    assert respuestas(db, crono) == {}


def test_el_error_de_csrf_no_lleva_al_panel_de_administracion(anonimo, url):
    html = anonimo.http.post(f"{url}/municipio", data={}).text
    assert "Volver a mi página" in html
    assert "/admin/" not in html


# --- municipio -------------------------------------------------------------------------


def nuevo_municipio(db, nombre="Cádiz"):
    return db.execute(
        "INSERT INTO municipios (nombre, lat, lon) VALUES (?, 36.5271, -6.2886)", (nombre,)
    ).lastrowid


def municipio_de(db, crono):
    return db.execute("SELECT municipio_id FROM cronos WHERE id = ?", (crono,)).fetchone()[0]


def test_cambiar_municipio(anonimo, db, crono, url):
    cadiz = nuevo_municipio(db)
    html = anonimo.get(url).text
    assert f'<option value="{cadiz}"' in html
    anonimo.post(f"{url}/municipio", {"municipio_id": str(cadiz)})
    assert municipio_de(db, crono) == cadiz
    assert "<strong>Cádiz</strong>" in anonimo.get(url).text


@pytest.mark.parametrize("valor", ["", "abc", "999", "-1"])
def test_municipio_invalido(anonimo, db, crono, municipio, url, valor):
    respuesta = anonimo.post(f"{url}/municipio", {"municipio_id": valor}, follow_redirects=True)
    assert municipio_de(db, crono) == municipio
    assert 'role="alert"' in respuesta.text


# --- asignación ------------------------------------------------------------------------


def asignar(db, turno, crono, calle):
    db.execute(
        "INSERT INTO asignaciones (turno_id, calle, crono_id) VALUES (?, ?, ?)", (turno, calle, crono)
    )


def test_la_asignacion_solo_se_ve_si_esta_publicada(anonimo, db, sede, crono, url):
    id_, turnos = nueva_competicion(db, sede, publicada=0)
    asignar(db, turnos[3, "manana"], crono, 7)
    html = anonimo.get(url).text
    assert "calle 7" not in html
    assert "Tu asignación" not in html
    assert "se publicarán más adelante" in html

    db.execute("UPDATE competiciones SET publicada = 1 WHERE id = ?", (id_,))
    html = anonimo.get(url).text
    assert "Tu asignación" in html
    assert "<strong>calle 7</strong>" in html
    assert "Mañana" in html


def test_publicada_sin_calle_para_este_crono(anonimo, db, sede, crono, municipio, url):
    id_, turnos = nueva_competicion(db, sede, publicada=1)
    otro = db.execute(
        "INSERT INTO cronos (nombre, email, municipio_id, token) VALUES ('Luis', 'l@example.com', ?, 'otro')",
        (municipio,),
    ).lastrowid
    asignar(db, turnos[3, "manana"], otro, 2)
    html = anonimo.get(url).text
    assert "Todavía no tienes calle asignada" in html
    assert "calle 2" not in html


def test_cada_crono_ve_solo_lo_suyo(anonimo, db, sede, crono, municipio):
    _, turnos = nueva_competicion(db, sede, publicada=1)
    otro = db.execute(
        "INSERT INTO cronos (nombre, email, municipio_id, token) VALUES ('Luis', 'l@example.com', ?, 'otro')",
        (municipio,),
    ).lastrowid
    asignar(db, turnos[3, "manana"], crono, 1)
    asignar(db, turnos[3, "tarde"], otro, 2)
    assert "calle 1" in anonimo.get("/c/token-inicial").text
    html = anonimo.get("/c/otro").text
    assert "calle 2" in html
    assert "calle 1" not in html


def test_regenerar_el_token_invalida_el_enlace(admin, anonimo, crono):
    assert anonimo.get("/c/token-inicial").status_code == 200
    admin.post(f"/admin/cronos/{crono}/token")
    assert anonimo.get("/c/token-inicial").status_code == 404


def test_el_admin_ve_el_enlace_personal(admin, crono):
    html = admin.get(f"/admin/cronos/{crono}/editar").text
    assert "http://localhost:5000/c/token-inicial" in html
