import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clonador  # noqa: E402


def crear(ruta, tam, datos_aleatorios=True):
    with open(ruta, "wb") as f:
        f.write(os.urandom(tam) if datos_aleatorios else b"\0" * tam)
    return str(ruta)


def test_clonar_archivo_a_archivo_con_verificacion(tmp_path):
    origen = crear(tmp_path / "a.img", 3 * 1024 * 1024 + 512)
    destino = crear(tmp_path / "b.img", 4 * 1024 * 1024, False)
    codigo = clonador.main(["clonar", origen, destino, "--si", "--verificar",
                            "--bs", "1M", "--silencioso"])
    assert codigo == 0
    tam = os.path.getsize(origen)
    assert open(destino, "rb").read(tam) == open(origen, "rb").read()


def test_destino_mas_pequeno_falla(tmp_path):
    origen = crear(tmp_path / "a.img", 2 * 1024 * 1024)
    destino = crear(tmp_path / "b.img", 1024 * 1024, False)
    assert clonador.main(["clonar", origen, destino, "--si"]) == 1


def test_mismo_origen_y_destino_falla(tmp_path):
    origen = crear(tmp_path / "a.img", 1024 * 1024)
    assert clonador.main(["clonar", origen, origen, "--si"]) == 1


def test_confirmacion_incorrecta_cancela(tmp_path, monkeypatch):
    origen = crear(tmp_path / "a.img", 1024 * 1024)
    destino = crear(tmp_path / "b.img", 1024 * 1024, False)
    monkeypatch.setattr("builtins.input", lambda _: "/dev/otro")
    assert clonador.main(["clonar", origen, destino]) == 1
    assert open(destino, "rb").read() == b"\0" * 1024 * 1024


def test_imagen_y_restaurar(tmp_path):
    origen = crear(tmp_path / "disco.img", 1024 * 1024)
    imagen = str(tmp_path / "copia.img")
    destino = crear(tmp_path / "nuevo.img", 2 * 1024 * 1024, False)
    assert clonador.main(["imagen", origen, imagen, "--si", "--verificar",
                          "--silencioso"]) == 0
    assert clonador.main(["restaurar", imagen, destino, "--si", "--verificar",
                          "--silencioso"]) == 0
    assert open(destino, "rb").read(1024 * 1024) == open(origen, "rb").read()


def test_sectores_ilegibles_se_rellenan_con_ceros(tmp_path, monkeypatch):
    origen = crear(tmp_path / "a.img", 64 * 1024)
    destino = crear(tmp_path / "b.img", 64 * 1024, False)
    malo = 10 * clonador.SECTOR
    pread_real = os.pread

    def pread_falso(fd, n, pos):
        if pos <= malo < pos + n:
            raise OSError(5, "Input/output error")
        return pread_real(fd, n, pos)

    monkeypatch.setattr(clonador.os, "pread", pread_falso)
    # Sin --ignorar-errores aborta
    assert clonador.main(["clonar", origen, destino, "--si", "--silencioso"]) == 1
    # Con --ignorar-errores continúa y avisa (código 3)
    log = tmp_path / "malos.txt"
    assert clonador.main(["clonar", origen, destino, "--si", "--silencioso",
                          "--ignorar-errores", "--log-errores", str(log)]) == 3
    assert log.read_text().split() == ["10"]
    a, b = open(origen, "rb").read(), open(destino, "rb").read()
    assert b[malo:malo + 512] == b"\0" * 512
    assert a[:malo] == b[:malo] and a[malo + 512:] == b[malo + 512:]


@pytest.mark.parametrize("texto,esperado", [("4M", 4 << 20), ("512K", 512 << 10),
                                            ("1GiB", 1 << 30), ("4096", 4096)])
def test_parsear_tamano(texto, esperado):
    assert clonador.parsear_tamano(texto) == esperado
