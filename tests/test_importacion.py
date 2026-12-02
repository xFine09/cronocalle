import os
import time

import pytest

from app import importacion as imp
from app.importacion import ErrorCSV, Mapeo, Turno, leer, marca

CABECERA = (
    "Marca temporal,Dirección de correo electrónico,Nombre y apellidos,Municipio de residencia,"
    "¿Puedes el sábado 19/12 por la mañana?,¿Puedes el sábado 19/12 por la tarde?,"
    "¿Qué turnos puedes el domingo 20/12?"
)


def csv_de(*filas: str, cabecera: str = CABECERA) -> bytes:
    return ("\n".join((cabecera, *filas)) + "\n").encode()


# --- leer -------------------------------------------------------------------


def test_lee_utf8_con_bom_y_comillas():
    contenido = "﻿Email,Comentario\na@x.es,\"Hola, qué tal\"\nb@x.es,\"dos\nlíneas\"\n".encode()
    tabla = leer(contenido)
    assert tabla.cabeceras == ("Email", "Comentario")
    assert tabla.filas == (("a@x.es", "Hola, qué tal"), ("b@x.es", "dos\nlíneas"))


@pytest.mark.parametrize("delimitador", [";", "\t", ","])
def test_detecta_el_delimitador(delimitador):
    texto = delimitador.join(["Email", "Municipio", "Sábado"]) + "\n"
    texto += delimitador.join(["a@x.es", "Cádiz", "Sí"]) + "\n"
    texto += delimitador.join(["b@x.es", "Rota", "No"]) + "\n"
    assert leer(texto.encode()).filas[1] == ("b@x.es", "Rota", "No")


def test_salta_filas_vacias_y_rellena_las_cortas():
    tabla = leer(b"a,b,c\n\n1,2\n,,\n4,5,6,7\n")
    assert tabla.filas == (("1", "2", ""), ("4", "5", "6"))


@pytest.mark.parametrize(
    "contenido, mensaje",
    [
        ("Email\na@x.es\n".encode("utf-16"), "UTF-8"),
        ("Email;Cádiz\n".encode("latin-1"), "UTF-8"),
        (b"", "vacío"),
        (b"  \n\n", "vacío"),
        (b"Email,Municipio\n", "ninguna respuesta"),
        (b",,\na,b,c\n", "primera fila"),
    ],
)
def test_errores_de_lectura(contenido, mensaje):
    with pytest.raises(ErrorCSV, match=mensaje):
        leer(contenido)


def test_demasiadas_filas(monkeypatch):
    monkeypatch.setattr(imp, "MAX_FILAS", 2)
    with pytest.raises(ErrorCSV, match="Demasiadas"):
        leer(b"a\n1\n2\n3\n")


# --- marca --------------------------------------------------------------------


@pytest.mark.parametrize(
    "celda, texto, esperado",
    [
        ("Sí", "Sí", True),
        ("SI", "sí", True),
        ("No", "Sí", False),
        ("Sin coche", "Sí", False),
        ("", "Sí", False),
        ("Mañana, Tarde", "Mañana", True),
        ("Mañana, Tarde", "tarde", True),
        ("Mañana", "Tarde", False),
        ("Sábado 19 mañana, Domingo 20 tarde", "domingo 20 TARDE", True),
        ("Sábado 19 mañana", "Sábado 19 tarde", False),
        ("Sí", "", False),
    ],
)
def test_marca(celda, texto, esperado):
    assert marca(celda, texto) is esperado


# --- autodetectar -------------------------------------------------------------

TURNOS = [Turno(1, "2026-12-19", "manana"), Turno(2, "2026-12-19", "tarde"), Turno(3, "2026-12-20", "manana")]


def test_autodetecta_un_form_tipico():
    tabla = leer(csv_de(
        "1/12/2026 10:00:00,ana@x.es,Ana Gil,Cádiz,Sí,No,Mañana",
        '1/12/2026 11:00:00,luis@x.es,Luis,Rota,No,Sí,"Mañana, Tarde"',
    ))
    propuesta = imp.autodetectar(tabla, TURNOS)
    assert (propuesta["email"], propuesta["nombre"], propuesta["municipio"]) == (1, 2, 3)
    assert propuesta["turnos"] == {1: (4, "Sí"), 2: (5, "Sí"), 3: (6, "Mañana")}


def test_autodetecta_fecha_en_letra_y_si_no():
    tabla = leer(b"Email,Localidad,Domingo 20 de diciembre\na@x.es,Rota,S\xc3\xad\nb@x.es,Rota,No\n")
    propuesta = imp.autodetectar(tabla, TURNOS)
    assert (propuesta["email"], propuesta["municipio"], propuesta["nombre"]) == (0, 1, None)
    assert propuesta["turnos"][3] == (2, "Sí")
    assert propuesta["turnos"][1] == (None, "Sí")


def test_autodetecta_casillas_de_un_dia_con_dos_turnos():
    tabla = leer(b"Email,Municipio,Turnos del 19/12\na@x.es,Rota,Tarde\n")
    propuesta = imp.autodetectar(tabla, TURNOS)
    assert propuesta["turnos"][1] == (2, "Mañana")
    assert propuesta["turnos"][2] == (2, "Tarde")


def test_valores_de_la_propuesta_para_el_formulario():
    propuesta = {"email": 1, "municipio": 3, "nombre": None, "turnos": {7: (4, "Sí"), 8: (None, "Sí")}}
    assert imp.valores_de(propuesta) == {
        "email": "1", "municipio": "3", "nombre": "",
        "col_7": "4", "texto_7": "Sí", "col_8": "", "texto_8": "Sí",
    }


# --- validar_mapeo ------------------------------------------------------------


def mapeo_form(**cambios):
    datos = {"turnos": "1,2,3", "email": "1", "municipio": "3", "nombre": "2",
             "col_1": "4", "texto_1": "Sí", "col_2": "5", "texto_2": "Sí",
             "col_3": "6", "texto_3": "Mañana"}
    datos.update(cambios)
    return datos


def test_mapeo_valido():
    mapeo, errores, _ = imp.validar_mapeo(mapeo_form(nombre="", col_2=""), 7, [1, 2, 3])
    assert errores == {}
    assert mapeo == Mapeo(1, 3, None, {1: (4, "Sí"), 3: (6, "Mañana")})


@pytest.mark.parametrize(
    "cambios, campo",
    [
        ({"email": ""}, "email"),
        ({"municipio": "9"}, "municipio"),
        ({"municipio": "-1"}, "municipio"),
        ({"email": "3"}, "email"),
        ({"nombre": "3"}, "nombre"),
        ({"texto_1": " "}, "texto_1"),
        ({"texto_1": "x" * 101}, "texto_1"),
        ({"col_1": "1"}, "col_1"),
        ({"col_1": "", "col_2": "", "col_3": ""}, "turnos"),
        ({"turnos": "1,2"}, "turnos"),
    ],
)
def test_mapeo_con_errores(cambios, campo):
    mapeo, errores, valores = imp.validar_mapeo(mapeo_form(**cambios), 7, [1, 2, 3])
    assert mapeo is None
    assert campo in errores


# --- analizar / aplicar -------------------------------------------------------


@pytest.fixture
def base(db):
    """Municipios, una competición con tres turnos (1, 2, 3 en TURNOS) y dos cronos."""
    m = {
        nombre: db.execute(
            "INSERT INTO municipios (nombre, lat, lon) VALUES (?, ?, ?)", (nombre, lat, lon)
        ).lastrowid
        for nombre, lat, lon in [("Cádiz", 36.53, -6.29), ("Rota", 36.62, -6.36),
                                 ("Jerez de la Frontera", 36.69, -6.14)]
    }
    sede = db.execute(
        "INSERT INTO sedes (nombre, lat, lon, calles) VALUES ('Piscina', 36.69, -6.14, 4)"
    ).lastrowid
    comp = db.execute("INSERT INTO competiciones (nombre, sede_id) VALUES ('Trofeo', ?)", (sede,)).lastrowid
    turnos = [
        db.execute(
            "INSERT INTO turnos (competicion_id, fecha, momento) VALUES (?, ?, ?)",
            (comp, t.fecha, t.momento),
        ).lastrowid
        for t in TURNOS
    ]

    def crono(nombre, email, municipio, activo=1):
        return db.execute(
            "INSERT INTO cronos (nombre, email, municipio_id, activo, token) VALUES (?, ?, ?, ?, ?)",
            (nombre, email, m[municipio], activo, f"tk-{email}"),
        ).lastrowid

    return {
        "db": db, "m": m, "comp": comp, "turnos": turnos,
        "ana": crono("Ana Gil", "ana@x.es", "Cádiz"),
        "bea": crono("Bea Ruiz", "bea@x.es", "Rota"),
        "crono": crono,
    }


def mapeo(base, nombre=2):
    t1, t2, t3 = base["turnos"]
    return Mapeo(1, 3, nombre, {t1: (4, "Sí"), t2: (5, "Sí"), t3: (6, "Mañana")})


def disponibilidad(db):
    filas = db.execute("SELECT crono_id, turno_id, disponible FROM disponibilidad")
    return {(c, t): d for c, t, d in filas}


def test_analiza_altas_cambios_y_errores(base):
    db = base["db"]
    tabla = leer(csv_de(
        "1/12 10:00,ANA@x.es,Ana,cadiz,Sí,No,Mañana",            # conocida, mismo municipio
        "1/12 10:05,bea@x.es,Bea,Jerez de la Frontera,Sí,Sí,",    # conocida, cambia de municipio
        "1/12 10:10,nuevo@x.es,Pedro Sanz,Rota,No,Sí,\"Mañana, Tarde\"",  # alta con nombre
        "1/12 10:15,anonimo@x.es,,Rota,Sí,Sí,",                   # alta sin nombre
        "1/12 10:20,,Sin Email,Rota,Sí,Sí,",                      # error: sin email
        "1/12 10:25,raro,Raro,Rota,Sí,Sí,",                       # error: email inválido
        "1/12 10:30,lejos@x.es,Lejos,Sevilla,Sí,Sí,",             # error: municipio desconocido
    ))
    a = imp.analizar(db, tabla, mapeo(base))
    t1, t2, t3 = base["turnos"]

    assert [r.email for r in a.respuestas] == ["ana@x.es", "bea@x.es", "nuevo@x.es", "anonimo@x.es"]
    assert [(r.nombre, r.email) for r in a.altas] == [("Pedro Sanz", "nuevo@x.es"), ("anonimo", "anonimo@x.es")]
    assert a.respuestas[0].valores == {t1: 1, t2: 0, t3: 1}
    assert a.respuestas[2].valores == {t1: 0, t2: 1, t3: 1}
    assert [(c.nombre, c.antes, c.despues) for c in a.cambios_municipio] == [
        ("Bea Ruiz", "Rota", "Jerez de la Frontera")
    ]
    assert [(e.fila, e.mensaje) for e in a.errores] == [
        (6, "Sin email."),
        (7, "El email no tiene un formato válido."),
        (8, "Municipio «Sevilla» no encontrado."),
    ]
    assert a.disponibles == {t1: (0, 3), t2: (0, 3), t3: (0, 2)}
    assert a.cambios == 12
    assert disponibilidad(db) == {}  # analizar no escribe


def test_varias_respuestas_del_mismo_email_gana_la_ultima(base):
    tabla = leer(csv_de(
        "1/12 10:00,ana@x.es,Ana,Cádiz,Sí,Sí,Mañana",
        "1/12 11:00,bea@x.es,Bea,Rota,Sí,Sí,Mañana",
        "1/12 12:00,Ana@X.es,Ana,Rota,No,No,",
    ))
    a = imp.analizar(base["db"], tabla, mapeo(base))
    assert a.sustituidas == 1
    ana = next(r for r in a.respuestas if r.email == "ana@x.es")
    assert ana.fila == 4
    assert set(ana.valores.values()) == {0}
    assert [c.despues for c in a.cambios_municipio] == ["Rota"]


def test_si_la_ultima_respuesta_tiene_error_no_se_importa_ese_email(base):
    tabla = leer(csv_de(
        "1/12 10:00,ana@x.es,Ana,Cádiz,Sí,Sí,Mañana",
        "1/12 12:00,ana@x.es,Ana,Marte,No,No,",
    ))
    a = imp.analizar(base["db"], tabla, mapeo(base))
    assert a.respuestas == ()
    assert [e.fila for e in a.errores] == [3]


def test_nombre_de_alta_demasiado_largo_usa_el_email(base):
    tabla = leer(csv_de("x,zz@x.es," + "N" * 101 + ",Rota,Sí,Sí,"))
    assert imp.analizar(base["db"], tabla, mapeo(base)).altas[0].nombre == "zz"


def test_sin_columna_de_nombre_las_altas_usan_el_email(base):
    tabla = leer(csv_de("x,pepe.lopez@x.es,Pepe López,Rota,Sí,Sí,"))
    assert imp.analizar(base["db"], tabla, mapeo(base, nombre=None)).altas[0].nombre == "pepe.lopez"


def test_inactivos_se_avisan_y_no_cuentan(base):
    db, t1 = base["db"], base["turnos"][0]
    base["crono"]("Ivo Paz", "ivo@x.es", "Rota", activo=0)
    a = imp.analizar(db, leer(csv_de("x,ivo@x.es,Ivo,Rota,Sí,Sí,Mañana")), mapeo(base))
    assert a.inactivos == ("Ivo Paz",)
    assert a.disponibles[t1] == (0, 0)


def test_cuenta_los_si_de_quien_no_esta_en_el_csv(base):
    db = base["db"]
    t1, t2, _ = base["turnos"]
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (base["bea"], t1))
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (base["ana"], t1))
    a = imp.analizar(db, leer(csv_de("x,ana@x.es,Ana,Cádiz,No,Sí,")), mapeo(base))
    assert a.disponibles[t1] == (2, 1)  # Bea sigue; Ana pasa a «No»
    assert a.disponibles[t2] == (0, 1)


def test_aplicar_y_reimportar_es_idempotente(base):
    db = base["db"]
    t1, t2, t3 = base["turnos"]
    otro = base["crono"]("Otro", "otro@x.es", "Rota")
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 1)", (otro, t1))  # no está en el CSV
    contenido = csv_de(
        "x,ana@x.es,Ana,Cádiz,Sí,No,Mañana",
        "x,bea@x.es,Bea,Jerez de la Frontera,No,Sí,",
        "x,nuevo@x.es,Pedro Sanz,Rota,Sí,Sí,\"Mañana, Tarde\"",
    )
    mapeado = Mapeo(1, 3, 2, {t1: (4, "Sí"), t3: (6, "Mañana")})  # la tarde no se importa

    imp.aplicar(db, imp.analizar(db, leer(contenido), mapeado))

    nuevo = db.execute("SELECT id, nombre, municipio_id, activo, token FROM cronos WHERE email = 'nuevo@x.es'").fetchone()
    assert (nuevo["nombre"], nuevo["municipio_id"], nuevo["activo"]) == ("Pedro Sanz", base["m"]["Rota"], 1)
    assert len(nuevo["token"]) > 20
    assert db.execute("SELECT municipio_id FROM cronos WHERE id = ?", (base["bea"],)).fetchone()[0] == base["m"]["Jerez de la Frontera"]
    assert disponibilidad(db) == {
        (otro, t1): 1,
        (base["ana"], t1): 1, (base["ana"], t3): 1,
        (base["bea"], t1): 0, (base["bea"], t3): 0,
        (nuevo["id"], t1): 1, (nuevo["id"], t3): 1,
    }

    otra_vez = imp.analizar(db, leer(contenido), mapeado)
    assert otra_vez.cambios == 0
    assert otra_vez.altas == [] and otra_vez.cambios_municipio == ()
    antes = disponibilidad(db)
    imp.aplicar(db, otra_vez)
    assert disponibilidad(db) == antes
    assert db.execute("SELECT count(*) FROM cronos").fetchone()[0] == 4


def test_reimportar_pisa_lo_respondido_en_el_portal_solo_de_los_del_csv(base):
    db, t1 = base["db"], base["turnos"][0]
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 0)", (base["ana"], t1))
    db.execute("INSERT INTO disponibilidad VALUES (?, ?, 0)", (base["bea"], t1))
    tabla = leer(csv_de("x,ana@x.es,Ana,Cádiz,Sí,Sí,"))
    imp.aplicar(db, imp.analizar(db, tabla, mapeo(base)))
    assert disponibilidad(db)[base["ana"], t1] == 1
    assert disponibilidad(db)[base["bea"], t1] == 0


# --- fichero entre pasos ---------------------------------------------------


def test_guardar_y_recuperar_fichero(tmp_path):
    nombre = imp.guardar_fichero(tmp_path / "subidas", b"Email\na@x.es\n")
    ruta = imp.ruta_fichero(tmp_path / "subidas", nombre)
    assert ruta.read_bytes() == b"Email\na@x.es\n"
    assert imp.ruta_fichero(tmp_path / "subidas", "0" * 32) is None
    assert imp.ruta_fichero(tmp_path / "subidas", "../../etc/passwd") is None


def test_guardar_borra_los_ficheros_de_mas_de_un_dia(tmp_path):
    viejo = imp.guardar_fichero(tmp_path, b"a\n1\n")
    hace_dos_dias = time.time() - 2 * 24 * 3600
    os.utime(tmp_path / f"{viejo}.csv", (hace_dos_dias, hace_dos_dias))
    ajeno = tmp_path / "notas.csv"
    ajeno.write_text("no tocar")
    os.utime(ajeno, (hace_dos_dias, hace_dos_dias))
    reciente = imp.guardar_fichero(tmp_path, b"a\n2\n")
    assert imp.ruta_fichero(tmp_path, viejo) is None
    assert imp.ruta_fichero(tmp_path, reciente) is not None
    assert ajeno.exists()
