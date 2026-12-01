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
    leer_real = clonador.leer

    def leer_falso(fd, n, pos):
        if pos <= malo < pos + n:
            raise OSError(5, "Input/output error")
        return leer_real(fd, n, pos)

    monkeypatch.setattr(clonador, "leer", leer_falso)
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


def test_restaurar_imagen_no_alineada_a_disco_rellena_sector(tmp_path):
    origen = crear(tmp_path / "a.img", 1000)  # no es múltiplo de 512
    destino = crear(tmp_path / "b.img", 1024, False)
    hash_, malos = clonador.copiar(origen, destino, 1000, 4096, False, False,
                                   destino_es_disco=True)
    datos = open(destino, "rb").read()
    assert datos[:1000] == open(origen, "rb").read() and datos[1000:] == b"\0" * 24
    assert malos == []


# --- Lógica de Windows (simulada, se ejecuta en cualquier sistema) ---------

@pytest.mark.parametrize("texto,numero", [
    ("PhysicalDrive1", 1), ("physicaldrive12", 12), (r"\\.\PhysicalDrive0", 0),
    ("C:", None), ("disco.img", None), ("/dev/sda", None),
])
def test_numero_disco_windows(texto, numero):
    assert clonador.numero_disco_windows(texto) == numero


DISCOS_FALSOS = {
    0: {"Number": 0, "Nombre": "SSD Sistema", "Size": 500 << 30,
        "IsSystem": True, "IsBoot": True, "Letras": ["C"]},
    1: {"Number": 1, "Nombre": "HDD Viejo", "Size": 250 << 30,
        "IsSystem": False, "IsBoot": False, "Letras": "D"},
    2: {"Number": 2, "Nombre": "SSD Nuevo", "Size": 1000 << 30,
        "IsSystem": False, "IsBoot": False, "Letras": ["E", "F"]},
    3: {"Number": 3, "Nombre": "USB", "Size": 16 << 30,
        "IsSystem": False, "IsBoot": False, "Letras": None},
}


@pytest.fixture
def windows_simulado(monkeypatch):
    monkeypatch.setattr(clonador, "ES_WINDOWS", True)
    monkeypatch.setattr(clonador, "es_admin", lambda: True)
    monkeypatch.setattr(clonador, "info_disco_windows", lambda n: DISCOS_FALSOS[n])


def test_windows_clonado_valido(windows_simulado):
    o, d = clonador.comprobar_seguridad("PhysicalDrive1", "PhysicalDrive2")
    assert o.montajes == ["D:"] and d.montajes == ["E:", "F:"]
    assert d.ruta == r"\\.\PhysicalDrive2" and d.es_disco


@pytest.mark.parametrize("origen,destino,mensaje", [
    ("PhysicalDrive1", "PhysicalDrive0", "sistema"),
    ("PhysicalDrive1", "PhysicalDrive1", "mismo"),
    ("PhysicalDrive1", "PhysicalDrive3", "pequeño"),
])
def test_windows_rechazos(windows_simulado, origen, destino, mensaje):
    with pytest.raises(clonador.ErrorClonado, match=mensaje):
        clonador.comprobar_seguridad(origen, destino)


def test_windows_requiere_admin(windows_simulado, monkeypatch):
    monkeypatch.setattr(clonador, "es_admin", lambda: False)
    with pytest.raises(clonador.ErrorClonado, match="administrador"):
        clonador.comprobar_seguridad("PhysicalDrive1", "PhysicalDrive2")


def test_windows_pone_destino_sin_conexion_y_lo_restaura(windows_simulado,
                                                          monkeypatch, tmp_path):
    llamadas = []
    monkeypatch.setattr(clonador, "_set_disco_offline",
                        lambda n, off: llamadas.append((n, off)))

    def copiar_falso(*a, **k):
        raise clonador.ErrorClonado("fallo simulado")

    scripts = []
    monkeypatch.setattr(clonador, "_powershell", lambda sc: scripts.append(sc) or "")
    monkeypatch.setattr(clonador, "copiar", copiar_falso)
    codigo = clonador.main(["clonar", "PhysicalDrive1", "PhysicalDrive2", "--si"])
    assert codigo == 1
    assert llamadas == [(2, True), (2, False)]  # se restaura aunque falle
    assert scripts == ["Write-VolumeCache -DriveLetter D"]  # caché del origen
