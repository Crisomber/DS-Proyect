#!/usr/bin/env python3
"""
antivirus.py - Detector de virus para Windows y Linux.

No incluye su propia base de virus (sería inútil frente a las bases reales,
con millones de firmas actualizadas a diario). Usa motores antivirus reales:

  * ClamAV               (Linux y Windows, gratuito y de código abierto)
  * Microsoft Defender   (incluido en Windows)

y añade encima: análisis rápido, progreso, cuarentena reversible y limpieza.

Uso por consola:
    python3 antivirus.py motores
    python3 antivirus.py analizar ~/Descargas
    python3 antivirus.py rapido --cuarentena
    python3 antivirus.py cuarentena            # ver archivos aislados
    python3 antivirus.py restaurar ID
    sudo python3 antivirus.py actualizar       # descargar firmas nuevas
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable

ES_WINDOWS = os.name == "nt"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErrorAntivirus(Exception):
    """Error que impide completar la operación."""


@dataclass
class Deteccion:
    ruta: str
    amenaza: str
    motor: str


@dataclass
class Resultado:
    analizados: int = 0
    detecciones: list[Deteccion] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    duracion: float = 0.0
    cancelado: bool = False


# al_progresar(analizados, total_o_None, ruta_actual)
FuncionProgreso = Callable[[int, "int | None", str], None]
FuncionDeteccion = Callable[[Deteccion], None]


def formato_tiempo(segundos: float) -> str:
    segundos = int(max(segundos, 0))
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h:d}:{m:02d}:{s:02d}"


def contar_archivos(rutas: list[str], cancelar: threading.Event | None = None) -> int:
    total = 0
    for ruta in rutas:
        if os.path.isfile(ruta):
            total += 1
            continue
        for _raiz, _dirs, archivos in os.walk(ruta):
            if cancelar is not None and cancelar.is_set():
                return total
            total += len(archivos)
    return total


# ---------------------------------------------------------------------------
# Motores
# ---------------------------------------------------------------------------

class Motor:
    nombre = "motor"

    def disponible(self) -> bool:
        raise NotImplementedError

    def version(self) -> str:
        return ""

    def escanear(self, rutas: list[str], *,
                 al_progresar: FuncionProgreso | None = None,
                 al_detectar: FuncionDeteccion | None = None,
                 informar: Callable[[str], None] = print,
                 cancelar: threading.Event | None = None) -> Resultado:
        raise NotImplementedError

    def actualizar(self, informar: Callable[[str], None] = print) -> bool:
        raise NotImplementedError


def _ejecutar_con_lineas(cmd: list[str], al_linea: Callable[[str], None],
                         cancelar: threading.Event | None) -> tuple[int, bool]:
    """Ejecuta `cmd` llamando a `al_linea` por cada línea. -> (código, cancelado)."""
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=SIN_VENTANA,
    )
    vigilante = None
    if cancelar is not None:
        def vigilar():
            while proc.poll() is None:
                if cancelar.wait(0.2):
                    proc.terminate()
                    return
        vigilante = threading.Thread(target=vigilar, daemon=True)
        vigilante.start()
    assert proc.stdout is not None
    for linea in proc.stdout:
        al_linea(linea.rstrip("\r\n"))
    codigo = proc.wait()
    return codigo, bool(cancelar is not None and cancelar.is_set())


# ----- ClamAV ---------------------------------------------------------------

_RE_CLAM = re.compile(r"^(?P<ruta>.+): (?P<estado>.+?)$")


def interpretar_linea_clamscan(linea: str) -> tuple[str, str, str | None] | None:
    """'ruta: Nombre FOUND' -> (ruta, 'encontrado', nombre). None si no es de archivo."""
    if linea.startswith(("LibClamAV", "WARNING:", "ERROR:", "-----", " ")) or not linea:
        return None
    m = _RE_CLAM.match(linea)
    if not m:
        return None
    ruta, estado = m.group("ruta"), m.group("estado")
    if estado.endswith(" FOUND"):
        return ruta, "encontrado", estado[: -len(" FOUND")]
    if estado.endswith(" ERROR"):
        return ruta, "error", estado
    if estado in ("OK", "Empty file", "Symbolic link", "Excluded"):
        return ruta, "ok", None
    return None


class MotorClamAV(Motor):
    nombre = "ClamAV"

    def __init__(self, base_datos: str | None = None):
        # base_datos: carpeta o archivo de firmas alternativo (para pruebas)
        self.base_datos = base_datos or os.environ.get("ANTIVIRUS_CLAMAV_DB")

    @staticmethod
    def _programa(nombre: str) -> str | None:
        ruta = shutil.which(nombre)
        if ruta:
            return ruta
        if ES_WINDOWS:
            for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                         os.environ.get("ProgramFiles(x86)", "")):
                candidato = os.path.join(base, "ClamAV", nombre + ".exe")
                if base and os.path.isfile(candidato):
                    return candidato
        return None

    def disponible(self) -> bool:
        return self._programa("clamscan") is not None

    def version(self) -> str:
        try:
            r = subprocess.run([self._programa("clamscan"), "--version"],
                               capture_output=True, text=True, timeout=30,
                               creationflags=SIN_VENTANA)
            return r.stdout.strip()
        except (OSError, subprocess.SubprocessError, TypeError):
            return ""

    def tiene_firmas(self) -> bool:
        if self.base_datos:
            return os.path.exists(self.base_datos)
        texto = self.version()  # "ClamAV 1.4.1/27470/fecha" si hay firmas
        return texto.count("/") >= 2

    def escanear(self, rutas, *, al_progresar=None, al_detectar=None,
                 informar=print, cancelar=None) -> Resultado:
        programa = self._programa("clamscan")
        if not programa:
            raise ErrorAntivirus("ClamAV no está instalado.")
        if not self.tiene_firmas():
            raise ErrorAntivirus(
                "ClamAV no tiene base de firmas. Pulsa 'Actualizar firmas' "
                "(o ejecuta: sudo freshclam).")
        resultado = Resultado()
        inicio = time.monotonic()

        informar("Contando archivos...")
        total = contar_archivos(rutas, cancelar)
        informar(f"{total} archivos por analizar. Cargando base de firmas "
                 "(puede tardar unos segundos)...")
        if al_progresar:
            al_progresar(0, total, "")

        cmd = [programa, "--recursive", "--stdout", "--no-summary",
               "--cross-fs=yes"]
        if self.base_datos:
            cmd.append(f"--database={self.base_datos}")
        cmd += ["--", *rutas]
        ultimo = 0.0

        def al_linea(linea: str) -> None:
            nonlocal ultimo
            info = interpretar_linea_clamscan(linea)
            if info is None:
                if linea.strip() and ("ERROR" in linea or "error" in linea):
                    resultado.errores.append(linea.strip())
                return
            ruta, estado, amenaza = info
            resultado.analizados += 1
            if estado == "encontrado":
                d = Deteccion(ruta, amenaza or "desconocida", self.nombre)
                resultado.detecciones.append(d)
                if al_detectar:
                    al_detectar(d)
            elif estado == "error":
                resultado.errores.append(f"{ruta}: {amenaza}")
            ahora = time.monotonic()
            if al_progresar and ahora - ultimo > 0.2:
                ultimo = ahora
                al_progresar(resultado.analizados, total, ruta)

        codigo, resultado.cancelado = _ejecutar_con_lineas(cmd, al_linea, cancelar)
        if al_progresar:
            al_progresar(resultado.analizados, total, "")
        if codigo not in (0, 1) and not resultado.cancelado and not resultado.analizados:
            raise ErrorAntivirus("ClamAV falló: "
                                 + ("; ".join(resultado.errores[-3:]) or f"código {codigo}"))
        resultado.duracion = time.monotonic() - inicio
        return resultado

    def actualizar(self, informar=print) -> bool:
        programa = self._programa("freshclam")
        if not programa:
            raise ErrorAntivirus("No se encontró freshclam (viene con ClamAV).")
        informar("Descargando firmas nuevas de ClamAV...")
        codigo, _ = _ejecutar_con_lineas([programa, "--stdout"],
                                         lambda l: l.strip() and informar("  " + l.strip()),
                                         None)
        if codigo != 0:
            informar("  AVISO: freshclam terminó con errores. En Linux necesita "
                     "permisos de administrador y, si el servicio "
                     "clamav-freshclam está activo, ya se actualiza solo.")
        return codigo == 0


# ----- Microsoft Defender ---------------------------------------------------

def interpretar_salida_defender(texto: str) -> list[tuple[str, str]]:
    """Extrae (ruta, amenaza) de la salida de MpCmdRun.exe -Scan."""
    detecciones = []
    amenaza = None
    for linea in texto.splitlines():
        m = re.match(r"\s*Threat\s*:\s*(.+)", linea)
        if m:
            amenaza = m.group(1).strip()
            continue
        m = re.match(r"\s*file\s*:\s*(.+)", linea, re.I)
        if m and amenaza:
            detecciones.append((m.group(1).strip(), amenaza))
    return detecciones


class MotorDefender(Motor):
    nombre = "Microsoft Defender"

    @staticmethod
    def _programa() -> str | None:
        if not ES_WINDOWS:
            return None
        candidatos = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                                   "Windows Defender", "MpCmdRun.exe")]
        plataforma = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                                  "Microsoft", "Windows Defender", "Platform")
        if os.path.isdir(plataforma):
            for v in sorted(os.listdir(plataforma), reverse=True):
                candidatos.insert(0, os.path.join(plataforma, v, "MpCmdRun.exe"))
        return next((c for c in candidatos if os.path.isfile(c)), None)

    def disponible(self) -> bool:
        return self._programa() is not None

    def escanear(self, rutas, *, al_progresar=None, al_detectar=None,
                 informar=print, cancelar=None) -> Resultado:
        programa = self._programa()
        if not programa:
            raise ErrorAntivirus("Microsoft Defender no está disponible.")
        resultado = Resultado()
        inicio = time.monotonic()
        informar("Contando archivos...")
        total = contar_archivos(rutas, cancelar)
        hecho = 0
        for ruta in rutas:
            if cancelar is not None and cancelar.is_set():
                resultado.cancelado = True
                break
            informar(f"Defender analizando {ruta} (no informa del avance archivo "
                     "a archivo)...")
            if al_progresar:
                al_progresar(hecho, None, ruta)
            lineas: list[str] = []
            codigo, cancelado = _ejecutar_con_lineas(
                [programa, "-Scan", "-ScanType", "3", "-File", ruta,
                 "-DisableRemediation"], lineas.append, cancelar)
            resultado.cancelado = resultado.cancelado or cancelado
            for archivo, amenaza in interpretar_salida_defender("\n".join(lineas)):
                d = Deteccion(archivo, amenaza, self.nombre)
                resultado.detecciones.append(d)
                if al_detectar:
                    al_detectar(d)
            if codigo not in (0, 2) and not cancelado:
                resultado.errores.append(f"{ruta}: Defender devolvió {codigo}: "
                                         + " ".join(lineas[-3:]))
            hecho += contar_archivos([ruta]) if total else 0
            resultado.analizados = hecho
            if al_progresar:
                al_progresar(hecho, total, "")
        resultado.duracion = time.monotonic() - inicio
        return resultado

    def actualizar(self, informar=print) -> bool:
        programa = self._programa()
        if not programa:
            raise ErrorAntivirus("Microsoft Defender no está disponible.")
        informar("Actualizando firmas de Microsoft Defender...")
        codigo, _ = _ejecutar_con_lineas([programa, "-SignatureUpdate"],
                                         lambda l: l.strip() and informar("  " + l.strip()),
                                         None)
        return codigo == 0


def motores() -> list[Motor]:
    """Todos los motores conocidos (disponibles o no), el preferido primero."""
    lista: list[Motor] = [MotorClamAV()]
    if ES_WINDOWS:
        lista.insert(0, MotorDefender())
    return lista


def motores_disponibles() -> list[Motor]:
    return [m for m in motores() if m.disponible()]


def instrucciones_instalacion() -> str:
    if ES_WINDOWS:
        return ("Windows ya incluye Microsoft Defender. Si está desactivado, "
                "actívalo en Seguridad de Windows, o instala ClamAV desde "
                "https://www.clamav.net/downloads")
    return ("Instala ClamAV y descarga sus firmas:\n"
            "    sudo apt install clamav clamav-freshclam      (Debian/Ubuntu/Kali)\n"
            "    sudo dnf install clamav clamav-update         (Fedora)\n"
            "    sudo freshclam")


# ---------------------------------------------------------------------------
# Análisis rápido: carpetas donde suele entrar el malware
# ---------------------------------------------------------------------------

def rutas_analisis_rapido() -> list[str]:
    casa = os.path.expanduser("~")
    if not ES_WINDOWS and os.environ.get("SUDO_USER"):
        casa = os.path.expanduser("~" + os.environ["SUDO_USER"])
    candidatas = [os.path.join(casa, n) for n in (
        "Downloads", "Descargas", "Desktop", "Escritorio", "Documents", "Documentos")]
    if ES_WINDOWS:
        appdata = os.environ.get("APPDATA", "")
        candidatas += [
            os.environ.get("TEMP", ""),
            os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup"),
            os.path.join(os.environ.get("ProgramData", ""),
                         r"Microsoft\Windows\Start Menu\Programs\StartUp"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp"),
        ]
    else:
        candidatas += ["/tmp", "/var/tmp", "/dev/shm",
                       os.path.join(casa, ".config", "autostart")]
    vistas, rutas = set(), []
    for r in candidatas:
        if r and os.path.isdir(r):
            real = os.path.normcase(os.path.realpath(r))
            if real not in vistas:
                vistas.add(real)
                rutas.append(r)
    return rutas


# ---------------------------------------------------------------------------
# Cuarentena
# ---------------------------------------------------------------------------

_CLAVE = 0x5A  # el contenido se guarda alterado para que no se pueda ejecutar


def _carpeta_cuarentena_por_defecto() -> str:
    if ES_WINDOWS:
        return os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                            "AntivirusDS", "Cuarentena")
    if os.geteuid() == 0:
        return "/var/lib/antivirus-ds/cuarentena"
    return os.path.join(os.path.expanduser("~"), ".local", "share",
                        "antivirus-ds", "cuarentena")


@dataclass
class Aislado:
    id: str
    ruta_original: str
    amenaza: str
    motor: str
    fecha: str
    tamano: int
    sha256: str


class Cuarentena:
    def __init__(self, carpeta: str | None = None):
        self.carpeta = carpeta or os.environ.get("ANTIVIRUS_CUARENTENA") \
            or _carpeta_cuarentena_por_defecto()

    def _rutas(self, id_: str) -> tuple[str, str]:
        base = os.path.join(self.carpeta, id_)
        return base + ".cuarentena", base + ".json"

    def poner(self, d: Deteccion) -> Aislado:
        """Mueve el archivo a la cuarentena, alterado para que no se ejecute."""
        os.makedirs(self.carpeta, mode=0o700, exist_ok=True)
        id_ = uuid.uuid4().hex[:12]
        datos_ruta, meta_ruta = self._rutas(id_)
        hash_ = hashlib.sha256()
        tamano = 0
        try:
            with open(d.ruta, "rb") as ent, open(datos_ruta, "wb") as sal:
                while bloque := ent.read(1 << 20):
                    hash_.update(bloque)
                    tamano += len(bloque)
                    sal.write(bytes(b ^ _CLAVE for b in bloque))
            os.chmod(datos_ruta, 0o600)
            aislado = Aislado(id_, os.path.abspath(d.ruta), d.amenaza, d.motor,
                              time.strftime("%Y-%m-%d %H:%M:%S"), tamano,
                              hash_.hexdigest())
            with open(meta_ruta, "w", encoding="utf-8") as f:
                json.dump(asdict(aislado), f, ensure_ascii=False, indent=2)
            os.remove(d.ruta)
        except OSError as e:
            for r in (datos_ruta, meta_ruta):
                if os.path.exists(r):
                    os.remove(r)
            raise ErrorAntivirus(f"No se pudo poner en cuarentena {d.ruta}: {e}") from e
        return aislado

    def listar(self) -> list[Aislado]:
        if not os.path.isdir(self.carpeta):
            return []
        lista = []
        for nombre in os.listdir(self.carpeta):
            if nombre.endswith(".json"):
                try:
                    with open(os.path.join(self.carpeta, nombre), encoding="utf-8") as f:
                        lista.append(Aislado(**json.load(f)))
                except (OSError, ValueError, TypeError):
                    continue
        return sorted(lista, key=lambda a: a.fecha, reverse=True)

    def restaurar(self, id_: str, destino: str | None = None) -> str:
        datos_ruta, meta_ruta = self._rutas(id_)
        if not os.path.exists(meta_ruta):
            raise ErrorAntivirus(f"No existe el elemento {id_} en la cuarentena.")
        with open(meta_ruta, encoding="utf-8") as f:
            aislado = Aislado(**json.load(f))
        destino = destino or aislado.ruta_original
        if os.path.exists(destino):
            raise ErrorAntivirus(f"Ya existe un archivo en {destino}.")
        os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
        with open(datos_ruta, "rb") as ent, open(destino, "wb") as sal:
            while bloque := ent.read(1 << 20):
                sal.write(bytes(b ^ _CLAVE for b in bloque))
        os.remove(datos_ruta)
        os.remove(meta_ruta)
        return destino

    def eliminar(self, id_: str) -> None:
        for r in self._rutas(id_):
            if os.path.exists(r):
                os.remove(r)


def eliminar_archivo(ruta: str) -> None:
    try:
        os.remove(ruta)
    except OSError as e:
        raise ErrorAntivirus(f"No se pudo eliminar {ruta}: {e}") from e


# ---------------------------------------------------------------------------
# Consola
# ---------------------------------------------------------------------------

def _elegir_motor(nombre: str | None) -> Motor:
    disponibles = motores_disponibles()
    if not disponibles:
        raise ErrorAntivirus("No hay ningún motor antivirus instalado.\n"
                             + instrucciones_instalacion())
    if nombre:
        for m in disponibles:
            if m.nombre.lower().startswith(nombre.lower()):
                return m
        raise ErrorAntivirus(f"Motor '{nombre}' no disponible. Disponibles: "
                             + ", ".join(m.nombre for m in disponibles))
    return disponibles[0]


def _progreso_consola(hecho: int, total: int | None, ruta: str) -> None:
    if not sys.stderr.isatty():
        return
    if total:
        texto = f"\r  {100 * hecho / total:5.1f}%  {hecho}/{total} archivos   "
    else:
        texto = f"\r  {hecho} archivos   "
    sys.stderr.write(texto)
    sys.stderr.flush()


def _analizar_cli(rutas: list[str], args) -> int:
    for r in rutas:
        if not os.path.exists(r):
            raise ErrorAntivirus(f"No existe: {r}")
    motor = _elegir_motor(args.motor)
    print(f"Motor: {motor.nombre}")
    print("Analizando:", ", ".join(rutas))

    def al_detectar(d: Deteccion) -> None:
        sys.stderr.write("\r")
        print(f"  [VIRUS] {d.amenaza}  ->  {d.ruta}")

    res = motor.escanear(rutas, al_progresar=_progreso_consola,
                         al_detectar=al_detectar)
    if sys.stderr.isatty():
        sys.stderr.write("\n")
    print(f"\nArchivos analizados: {res.analizados}   "
          f"Amenazas: {len(res.detecciones)}   "
          f"Tiempo: {formato_tiempo(res.duracion)}")
    for e in res.errores[:10]:
        print(f"  (no se pudo analizar) {e}")

    if res.detecciones and (args.cuarentena or args.eliminar):
        cuarentena = Cuarentena()
        for d in res.detecciones:
            try:
                if args.eliminar:
                    eliminar_archivo(d.ruta)
                    print(f"  Eliminado: {d.ruta}")
                else:
                    a = cuarentena.poner(d)
                    print(f"  En cuarentena ({a.id}): {d.ruta}")
            except ErrorAntivirus as e:
                print(f"  Error: {e}")
    elif res.detecciones:
        print("\nUsa --cuarentena para aislarlos o --eliminar para borrarlos.")
    if res.cancelado:
        return 130
    return 1 if res.detecciones else 0


def main(argv: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="antivirus",
                                description="Detector de virus (ClamAV / Defender).")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("motores", help="muestra los motores antivirus disponibles")

    for nombre, ayuda in (("analizar", "analiza archivos o carpetas"),
                          ("rapido", "analiza descargas, escritorio, temporales...")):
        sp = sub.add_parser(nombre, help=ayuda)
        if nombre == "analizar":
            sp.add_argument("rutas", nargs="+")
        sp.add_argument("--motor", help="ClamAV o Defender")
        grupo = sp.add_mutually_exclusive_group()
        grupo.add_argument("--cuarentena", action="store_true",
                           help="aísla los archivos infectados")
        grupo.add_argument("--eliminar", action="store_true",
                           help="borra los archivos infectados")

    sub.add_parser("cuarentena", help="lista los archivos aislados")
    r = sub.add_parser("restaurar", help="devuelve un archivo de la cuarentena")
    r.add_argument("id")
    b = sub.add_parser("borrar", help="borra definitivamente un archivo aislado")
    b.add_argument("id")
    a = sub.add_parser("actualizar", help="descarga firmas nuevas")
    a.add_argument("--motor")

    args = p.parse_args(argv)
    try:
        if args.comando == "motores":
            for m in motores():
                estado = "disponible" if m.disponible() else "no instalado"
                extra = f"  ({m.version()})" if m.disponible() and m.version() else ""
                print(f"  {m.nombre:<20} {estado}{extra}")
            if not motores_disponibles():
                print("\n" + instrucciones_instalacion())
            return 0
        if args.comando == "analizar":
            return _analizar_cli(args.rutas, args)
        if args.comando == "rapido":
            return _analizar_cli(rutas_analisis_rapido(), args)
        if args.comando == "cuarentena":
            lista = Cuarentena().listar()
            if not lista:
                print("La cuarentena está vacía.")
            for x in lista:
                print(f"  {x.id}  {x.fecha}  {x.amenaza:<30}  {x.ruta_original}")
            return 0
        if args.comando == "restaurar":
            print("Restaurado en", Cuarentena().restaurar(args.id))
            return 0
        if args.comando == "borrar":
            Cuarentena().eliminar(args.id)
            print("Borrado definitivamente.")
            return 0
        if args.comando == "actualizar":
            return 0 if _elegir_motor(args.motor).actualizar() else 1
    except ErrorAntivirus as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrumpido.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
