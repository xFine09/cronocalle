"""Copia de seguridad diaria (copia_seguridad.py) e init_db.py --actualizar."""

import sqlite3
import stat
import sys
from datetime import date, datetime, time

import pytest

import copia_seguridad as cs
import init_db


def test_copia_coherente_y_privada(ruta_db, db, municipio, tmp_path):
    destino = tmp_path / "copias"
    ruta = cs.hacer_copia(ruta_db, destino, date(2026, 12, 2))
    assert ruta.name == "cronos-2026-12-02.sqlite3"
    assert stat.S_IMODE(ruta.stat().st_mode) == 0o600
    copia = sqlite3.connect(ruta)
    assert copia.execute("SELECT nombre FROM municipios").fetchall() == [("Écija",)]
    copia.close()
    assert [p.name for p in destino.iterdir()] == [ruta.name]  # sin temporales


def test_rehacer_la_copia_del_dia_la_sustituye(ruta_db, db, tmp_path):
    destino = tmp_path / "copias"
    cs.hacer_copia(ruta_db, destino, date(2026, 12, 2))
    db.execute("INSERT INTO municipios (nombre, lat, lon) VALUES ('Osuna', 37.2, -5.1)")
    ruta = cs.hacer_copia(ruta_db, destino, date(2026, 12, 2))
    with sqlite3.connect(ruta) as copia:
        assert copia.execute("SELECT COUNT(*) FROM municipios").fetchone()[0] == 1


def test_copia_con_transaccion_abierta(ruta_db, db, tmp_path):
    """La API de copia de SQLite no ve lo que aún no se ha confirmado."""
    otra = sqlite3.connect(ruta_db)
    otra.execute("BEGIN")
    otra.execute("INSERT INTO municipios (nombre, lat, lon) VALUES ('Osuna', 37.2, -5.1)")
    ruta = cs.hacer_copia(ruta_db, tmp_path, date(2026, 12, 2))
    otra.rollback()
    otra.close()
    with sqlite3.connect(ruta) as copia:
        assert copia.execute("SELECT COUNT(*) FROM municipios").fetchone()[0] == 0


def test_sin_base_no_crea_nada(tmp_path):
    falta = tmp_path / "no-existe.sqlite3"
    with pytest.raises(cs.ErrorCopia):
        cs.hacer_copia(falta, tmp_path / "copias", date(2026, 12, 2))
    assert not falta.exists()


def test_podar_conserva_las_mas_recientes(tmp_path):
    for dia in range(1, 6):
        (tmp_path / f"cronos-2026-12-0{dia}.sqlite3").write_bytes(b"")
    (tmp_path / "otra-cosa.sqlite3").write_bytes(b"")
    borradas = cs.podar(tmp_path, 3)
    assert [p.name for p in borradas] == ["cronos-2026-12-01.sqlite3", "cronos-2026-12-02.sqlite3"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "cronos-2026-12-03.sqlite3",
        "cronos-2026-12-04.sqlite3",
        "cronos-2026-12-05.sqlite3",
        "otra-cosa.sqlite3",
    ]


def test_podar_nunca_borra_la_ultima(tmp_path):
    (tmp_path / "cronos-2026-12-01.sqlite3").write_bytes(b"")
    assert cs.podar(tmp_path, 0) == []


@pytest.mark.parametrize(
    ("ahora", "esperada"),
    [
        (datetime(2026, 12, 2, 1, 0), datetime(2026, 12, 2, 3, 30)),
        (datetime(2026, 12, 2, 3, 30), datetime(2026, 12, 3, 3, 30)),
        (datetime(2026, 12, 31, 23, 0), datetime(2027, 1, 1, 3, 30)),
    ],
)
def test_proxima_copia(ahora, esperada):
    assert cs.proxima(ahora, time(3, 30)) == esperada


@pytest.mark.parametrize("texto", ["3:30", "25:00", "mañana", ""])
def test_hora_invalida(texto):
    if texto == "3:30":
        assert cs.leer_hora(texto) == time(3, 30)
    else:
        with pytest.raises(cs.ErrorCopia):
            cs.leer_hora(texto)


def test_actualizar_anade_tablas_sin_tocar_datos(ruta_db, db, municipio, monkeypatch):
    db.execute("DROP TABLE intentos_login")  # como una base de antes del límite de login
    monkeypatch.setattr(init_db.Config, "DATABASE_PATH", ruta_db)
    monkeypatch.setattr(sys, "argv", ["init_db.py", "--actualizar"])
    assert init_db.main() == 0
    tablas = {f[0] for f in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "intentos_login" in tablas
    assert [f[0] for f in db.execute("SELECT nombre FROM municipios")] == ["Écija"]


def test_actualizar_crea_la_base_si_falta(tmp_path, monkeypatch):
    ruta = tmp_path / "nueva.sqlite3"
    monkeypatch.setattr(init_db.Config, "DATABASE_PATH", ruta)
    monkeypatch.setattr(init_db.Config, "UPLOAD_DIR", tmp_path / "importaciones")
    monkeypatch.setattr(sys, "argv", ["init_db.py", "--actualizar"])
    assert init_db.main() == 0
    with sqlite3.connect(ruta) as db:
        assert db.execute("SELECT COUNT(*) FROM municipios").fetchone()[0] == 45
