import hashlib
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import antivirus as av  # noqa: E402

# Archivo de prueba EICAR: estándar, inofensivo, todos los antivirus lo detectan.
# Se construye en partes para que este archivo de código no sea detectado.
EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR" + "-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")


def test_interpretar_linea_clamscan():
    f = av.interpretar_linea_clamscan
    assert f("/home/a/b.exe: Win.Trojan.Agent-123 FOUND") == \
        ("/home/a/b.exe", "encontrado", "Win.Trojan.Agent-123")
    assert f("/home/a: con dos puntos.txt: OK") == ("/home/a: con dos puntos.txt", "ok", None)
    assert f("/x/vacio: Empty file") == ("/x/vacio", "ok", None)
    assert f("/x/y: Access denied. ERROR")[1] == "error"
    assert f("LibClamAV Warning: algo") is None
    assert f("") is None


def test_interpretar_salida_defender():
    salida = """Scan starting...
Scan finished.
Scanning C:\\pruebas found 2 threats.

<===========================LIST OF DETECTED THREATS==========================>
----------------------------- Threat information ------------------------------
Threat                  : Virus:DOS/EICAR_Test_File
Resources               : 2 total
    file                : C:\\pruebas\\a.com
    file                : C:\\pruebas\\b.txt
-------------------------------------------------------------------------------
"""
    assert av.interpretar_salida_defender(salida) == [
        ("C:\\pruebas\\a.com", "Virus:DOS/EICAR_Test_File"),
        ("C:\\pruebas\\b.txt", "Virus:DOS/EICAR_Test_File"),
    ]
    assert av.interpretar_salida_defender("Scan finished.\n") == []


def test_cuarentena_ida_y_vuelta(tmp_path):
    archivo = tmp_path / "malo.exe"
    contenido = os.urandom(3 * 1024 * 1024 + 7)
    archivo.write_bytes(contenido)
    c = av.Cuarentena(str(tmp_path / "cuarentena"))
    a = c.poner(av.Deteccion(str(archivo), "Prueba", "test"))
    assert not archivo.exists()
    guardado = (tmp_path / "cuarentena" / f"{a.id}.cuarentena").read_bytes()
    assert guardado != contenido and len(guardado) == len(contenido)  # alterado
    assert a.sha256 == hashlib.sha256(contenido).hexdigest()
    assert [x.id for x in c.listar()] == [a.id]
    assert c.restaurar(a.id) == str(archivo)
    assert archivo.read_bytes() == contenido
    assert c.listar() == []


def test_restaurar_no_sobrescribe(tmp_path):
    archivo = tmp_path / "x.bin"
    archivo.write_bytes(b"1")
    c = av.Cuarentena(str(tmp_path / "q"))
    a = c.poner(av.Deteccion(str(archivo), "P", "t"))
    archivo.write_bytes(b"otro")
    with pytest.raises(av.ErrorAntivirus, match="Ya existe"):
        c.restaurar(a.id)


requiere_clamav = pytest.mark.skipif(not shutil.which("clamscan"),
                                     reason="ClamAV no instalado")


def _carpeta_con_eicar(tmp_path):
    carpeta = tmp_path / "docs"
    (carpeta / "sub").mkdir(parents=True)
    for i in range(20):
        (carpeta / f"limpio_{i}.txt").write_text(f"archivo limpio {i}")
    (carpeta / "sub" / "premio.exe").write_text(EICAR)
    return carpeta


@requiere_clamav
def test_clamav_detecta_eicar_con_firma_propia(tmp_path):
    datos = EICAR.encode()
    firmas = tmp_path / "eicar.hdb"
    firmas.write_text(f"{hashlib.md5(datos).hexdigest()}:{len(datos)}:Eicar-Prueba\n")
    carpeta = _carpeta_con_eicar(tmp_path)
    progreso, avisos = [], []
    res = av.MotorClamAV(str(firmas)).escanear(
        [str(carpeta)], al_progresar=lambda *a: progreso.append(a),
        al_detectar=avisos.append, informar=lambda m: None)
    assert res.analizados == 21
    assert [os.path.basename(d.ruta) for d in res.detecciones] == ["premio.exe"]
    assert avisos == res.detecciones
    assert progreso[-1][:2] == (21, 21)


@requiere_clamav
@pytest.mark.skipif(os.environ.get("ANTIVIRUS_FIRMAS_REALES") != "1",
                    reason="necesita la base de firmas oficial (freshclam)")
def test_clamav_firmas_oficiales_detectan_eicar(tmp_path):
    carpeta = _carpeta_con_eicar(tmp_path)
    motor = av.MotorClamAV()
    assert motor.tiene_firmas()
    res = motor.escanear([str(carpeta)], informar=print)
    assert len(res.detecciones) == 1
    assert "eicar" in res.detecciones[0].amenaza.lower()


def test_cli_sin_motores(monkeypatch, capsys):
    monkeypatch.setattr(av, "motores_disponibles", lambda: [])
    assert av.main(["analizar", "."]) == 2
    assert "No hay ningún motor" in capsys.readouterr().err


def test_elegir_motor_por_parte_del_nombre(monkeypatch):
    defender, clam = av.MotorDefender(), av.MotorClamAV()
    monkeypatch.setattr(av, "motores_disponibles", lambda: [defender, clam])
    assert av._elegir_motor("defender") is defender
    assert av._elegir_motor("Microsoft Defender") is defender
    assert av._elegir_motor("clam") is clam
    assert av._elegir_motor(None) is defender
    with pytest.raises(av.ErrorAntivirus):
        av._elegir_motor("kaspersky")
