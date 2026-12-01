#!/usr/bin/env python3
"""
clonador.py - Clonador de discos duros sector a sector (Windows y Linux).

Copia el contenido completo de un disco (o un archivo de imagen) a otro,
incluyendo tabla de particiones, gestor de arranque y datos.

Uso rápido en Windows (terminal "Ejecutar como administrador"):
    python clonador.py listar
    python clonador.py clonar PhysicalDrive1 PhysicalDrive2 --verificar

Uso rápido en Linux:
    sudo python3 clonador.py listar
    sudo python3 clonador.py clonar /dev/sdX /dev/sdY --verificar

ADVERTENCIA: el destino se sobrescribe por completo. Todo lo que contenga
se pierde. Revisa dos veces los nombres de los discos antes de confirmar.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

SECTOR = 512
BLOQUE_POR_DEFECTO = 4 * 1024 * 1024  # 4 MiB
ES_WINDOWS = os.name == "nt"
O_BINARY = getattr(os, "O_BINARY", 0)  # imprescindible en Windows

_RE_DISCO_WINDOWS = re.compile(r"(?:\\\\[.?]\\)?physicaldrive(\d+)", re.I)


class ErrorClonado(Exception):
    """Error que impide clonar de forma segura."""


# ---------------------------------------------------------------------------
# Utilidades generales
# ---------------------------------------------------------------------------

def formato_tamano(n: float) -> str:
    for unidad in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unidad == "TiB":
            return f"{n:.1f} {unidad}" if unidad != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TiB"


def formato_tiempo(segundos: float) -> str:
    segundos = int(max(segundos, 0))
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h:d}:{m:02d}:{s:02d}"


def parsear_tamano(texto: str) -> int:
    """Convierte '4M', '512K', '1G' o '65536' a bytes."""
    texto = texto.strip().upper().removesuffix("IB").removesuffix("B")
    multiplicadores = {"K": 1024, "M": 1024**2, "G": 1024**3}
    try:
        if texto and texto[-1] in multiplicadores:
            valor = int(texto[:-1]) * multiplicadores[texto[-1]]
        else:
            valor = int(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"tamaño no válido: {texto}")
    if valor <= 0 or valor % SECTOR:
        raise argparse.ArgumentTypeError(
            f"el tamaño de bloque debe ser múltiplo de {SECTOR} bytes"
        )
    return valor


def numero_disco_windows(ruta: str) -> int | None:
    """'PhysicalDrive2' o '\\\\.\\PhysicalDrive2' -> 2. Otro texto -> None."""
    m = _RE_DISCO_WINDOWS.fullmatch(ruta.strip())
    return int(m.group(1)) if m else None


def normalizar_ruta(ruta: str) -> str:
    if ES_WINDOWS:
        n = numero_disco_windows(ruta)
        if n is not None:
            return rf"\\.\PhysicalDrive{n}"
    return ruta


def es_admin() -> bool:
    if ES_WINDOWS:
        import ctypes
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


def leer(fd: int, n: int, pos: int) -> bytes:
    if hasattr(os, "pread"):
        return os.pread(fd, n, pos)
    os.lseek(fd, pos, os.SEEK_SET)
    return os.read(fd, n)


def escribir(fd: int, datos: bytes, pos: int) -> None:
    vista = memoryview(datos)
    escrito = 0
    while escrito < len(datos):
        if hasattr(os, "pwrite"):
            n = os.pwrite(fd, vista[escrito:], pos + escrito)
        else:
            os.lseek(fd, pos + escrito, os.SEEK_SET)
            n = os.write(fd, vista[escrito:])
        if n <= 0:
            raise OSError(f"no se pudo escribir en la posición {pos + escrito}")
        escrito += n


# ---------------------------------------------------------------------------
# Información de dispositivos (común)
# ---------------------------------------------------------------------------

@dataclass
class Dispositivo:
    ruta: str
    es_disco: bool            # True: disco físico; False: archivo de imagen
    tamano: int
    disco_fisico: str | None  # identificador del disco físico subyacente
    montajes: list[str] = field(default_factory=list)
    es_sistema: bool = False  # contiene el sistema operativo en ejecución
    nombre: str = ""


def describir(ruta: str) -> Dispositivo:
    if ES_WINDOWS:
        return _describir_windows(ruta)
    return _describir_linux(ruta)


def _describir_archivo(ruta: str) -> Dispositivo:
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        raise ErrorClonado(f"{ruta} no existe o no es un archivo.")
    return Dispositivo(ruta, False, os.path.getsize(ruta), None)


# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------

def _es_bloque_linux(ruta: str) -> bool:
    try:
        return stat.S_ISBLK(os.stat(ruta).st_mode)
    except FileNotFoundError:
        return False


def _lsblk(*args: str) -> dict:
    salida = subprocess.run(
        ["lsblk", "--json", "--bytes", *args],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(salida)


def _montajes_linux(ruta: str) -> list[str]:
    montajes: list[str] = []

    def recorrer(nodos):
        for nodo in nodos:
            montajes.extend(m for m in (nodo.get("mountpoints") or []) if m)
            recorrer(nodo.get("children", []))

    recorrer(_lsblk("-o", "PATH,MOUNTPOINTS", ruta).get("blockdevices", []))
    return montajes


def _disco_padre_linux(ruta: str) -> str:
    try:
        padre = subprocess.run(
            ["lsblk", "-no", "PKNAME", ruta],
            check=True, capture_output=True, text=True,
        ).stdout.strip().splitlines()
    except subprocess.CalledProcessError:
        padre = []
    return f"/dev/{padre[0]}" if padre and padre[0] else ruta


def _describir_linux(ruta: str) -> Dispositivo:
    real = os.path.realpath(ruta)
    if not _es_bloque_linux(real):
        return _describir_archivo(real)
    fd = os.open(real, os.O_RDONLY)
    try:
        tamano = os.lseek(fd, 0, os.SEEK_END)
    finally:
        os.close(fd)
    montajes = _montajes_linux(real)
    return Dispositivo(real, True, tamano, _disco_padre_linux(real), montajes,
                       es_sistema="/" in montajes)


def _listar_linux() -> None:
    datos = _lsblk("-o", "NAME,PATH,SIZE,TYPE,MODEL,TRAN,MOUNTPOINTS")
    print(f"{'DISPOSITIVO':<16}{'TAMAÑO':>12}  {'TIPO':<6}{'BUS':<6}"
          f"{'MODELO':<26}MONTAJE")

    def imprimir(nodo, nivel=0):
        if nodo.get("type") in ("loop", "rom") and nivel == 0:
            return
        montajes = ", ".join(m for m in (nodo.get("mountpoints") or []) if m)
        nombre = "  " * nivel + ("└─" if nivel else "") + nodo["path"]
        print(f"{nombre:<16}{formato_tamano(int(nodo['size'] or 0)):>12}  "
              f"{nodo.get('type') or '':<6}{(nodo.get('tran') or ''):<6}"
              f"{(nodo.get('model') or '')[:25]:<26}{montajes}")
        for hijo in nodo.get("children", []):
            imprimir(hijo, nivel + 1)

    for disco in datos.get("blockdevices", []):
        imprimir(disco)


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------

_PS_INFO_DISCO = r"""
function Info($d) {
  $letras = @(Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue |
              Where-Object { $_.DriveLetter } | ForEach-Object { [string]$_.DriveLetter })
  [pscustomobject]@{
    Number = $d.Number; Nombre = $d.FriendlyName; Size = $d.Size
    Bus = [string]$d.BusType; Estilo = [string]$d.PartitionStyle
    IsSystem = $d.IsSystem; IsBoot = $d.IsBoot; IsOffline = $d.IsOffline
    Letras = $letras
  }
}
"""


def _powershell(script: str) -> str:
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; " + script],
            capture_output=True, text=True,
            # Sin ventana de consola cuando se usa desde la interfaz gráfica.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as e:
        raise ErrorClonado(f"no se pudo ejecutar PowerShell: {e}") from e
    if r.returncode != 0:
        raise ErrorClonado(f"PowerShell falló: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def _como_lista(valor) -> list:
    if valor is None:
        return []
    return valor if isinstance(valor, list) else [valor]


def info_disco_windows(numero: int) -> dict:
    salida = _powershell(
        _PS_INFO_DISCO + f"Info (Get-Disk -Number {numero}) | ConvertTo-Json -Compress"
    )
    return json.loads(salida)


def discos_windows() -> list[dict]:
    salida = _powershell(
        _PS_INFO_DISCO
        + "ConvertTo-Json -Compress -InputObject @(Get-Disk | Sort-Object Number "
          "| ForEach-Object { Info $_ })"
    )
    return _como_lista(json.loads(salida))


def _describir_windows(ruta: str) -> Dispositivo:
    numero = numero_disco_windows(ruta)
    if numero is None:
        return _describir_archivo(ruta)
    try:
        info = info_disco_windows(numero)
    except ErrorClonado as e:
        raise ErrorClonado(f"No se encontró el disco {numero}: {e}")
    return Dispositivo(
        ruta=rf"\\.\PhysicalDrive{numero}",
        es_disco=True,
        tamano=int(info["Size"]),
        disco_fisico=str(numero),
        montajes=[f"{l}:" for l in _como_lista(info.get("Letras"))],
        es_sistema=bool(info.get("IsSystem") or info.get("IsBoot")),
        nombre=info.get("Nombre") or "",
    )


def _set_disco_offline(numero: int, offline: bool) -> None:
    if offline:
        _powershell(f"Set-Disk -Number {numero} -IsOffline $true; "
                    f"Set-Disk -Number {numero} -IsReadOnly $false")
    else:
        _powershell(f"Set-Disk -Number {numero} -IsOffline $false")


def _listar_windows() -> None:
    print(f"{'DISCO':<22}{'TAMAÑO':>12}  {'BUS':<8}{'TABLA':<6}"
          f"{'MODELO':<28}UNIDADES")
    for d in discos_windows():
        letras = ", ".join(f"{l}:" for l in _como_lista(d.get("Letras")))
        marcas = []
        if d.get("IsSystem") or d.get("IsBoot"):
            marcas.append("[SISTEMA]")
        if d.get("IsOffline"):
            marcas.append("[SIN CONEXIÓN]")
        print(f"{'PhysicalDrive' + str(d['Number']):<22}"
              f"{formato_tamano(int(d.get('Size') or 0)):>12}  "
              f"{(d.get('Bus') or '').replace('File Backed ', '')[:7]:<8}{(d.get('Estilo') or ''):<6}"
              f"{(d.get('Nombre') or '')[:27]:<28}{letras} {' '.join(marcas)}")


# ---------------------------------------------------------------------------
# Lista de discos (para la interfaz gráfica)
# ---------------------------------------------------------------------------

def listar_discos() -> list[Dispositivo]:
    """Discos físicos conectados, con tamaño, modelo y unidades montadas."""
    if ES_WINDOWS:
        return [
            Dispositivo(
                ruta=rf"\\.\PhysicalDrive{d['Number']}", es_disco=True,
                tamano=int(d.get("Size") or 0), disco_fisico=str(d["Number"]),
                montajes=[f"{l}:" for l in _como_lista(d.get("Letras"))],
                es_sistema=bool(d.get("IsSystem") or d.get("IsBoot")),
                nombre=" ".join(x for x in (
                    d.get("Nombre") or "",
                    (d.get("Bus") or "").replace("File Backed ", ""),
                ) if x),
            )
            for d in discos_windows()
        ]

    mostrar_loop = os.environ.get("CLONADOR_MOSTRAR_LOOP") == "1"
    datos = _lsblk("-o", "PATH,SIZE,TYPE,MODEL,TRAN,MOUNTPOINTS")
    discos = []
    for nodo in datos.get("blockdevices", []):
        tipo = nodo.get("type")
        if not (tipo == "disk" or (tipo == "loop" and mostrar_loop)):
            continue
        if not int(nodo.get("size") or 0):
            continue
        montajes: list[str] = []

        def recorrer(n):
            montajes.extend(m for m in (n.get("mountpoints") or []) if m)
            for h in n.get("children", []):
                recorrer(h)

        recorrer(nodo)
        discos.append(Dispositivo(
            ruta=nodo["path"], es_disco=True, tamano=int(nodo["size"]),
            disco_fisico=nodo["path"], montajes=montajes,
            es_sistema="/" in montajes or "/boot" in montajes,
            nombre=" ".join(x for x in ((nodo.get("model") or "").strip(),
                                        (nodo.get("tran") or "").upper()) if x),
        ))
    return discos


# ---------------------------------------------------------------------------
# Comprobaciones de seguridad
# ---------------------------------------------------------------------------

def _avisar_stderr(texto: str) -> None:
    print(texto, file=sys.stderr)


def comprobar_seguridad(origen: str, destino: str,
                        avisar: Callable[[str], None] = _avisar_stderr,
                        ) -> tuple[Dispositivo, Dispositivo]:
    o = describir(origen)
    if not ES_WINDOWS and not os.path.exists(destino):
        raise ErrorClonado(
            f"El destino {destino} no existe. (Para crear una imagen nueva "
            f"usa el subcomando 'imagen'.)"
        )
    d = describir(destino)

    if (o.es_disco or d.es_disco) and not es_admin():
        raise ErrorClonado(
            "Se necesitan permisos de administrador "
            + ("(abre la terminal con 'Ejecutar como administrador')."
               if ES_WINDOWS else "(ejecuta con sudo).")
        )
    if os.path.normcase(o.ruta) == os.path.normcase(d.ruta):
        raise ErrorClonado("El origen y el destino son el mismo.")
    if o.es_disco and d.es_disco and o.disco_fisico == d.disco_fisico:
        raise ErrorClonado("El origen y el destino están en el mismo disco físico.")
    if d.es_sistema:
        raise ErrorClonado(
            f"El destino {d.ruta} es el disco del sistema operativo en uso. "
            "Nunca se puede sobrescribir."
        )
    if d.montajes and not ES_WINDOWS:
        raise ErrorClonado(
            f"El destino {destino} (o alguna partición suya) está montado en: "
            f"{', '.join(d.montajes)}. Desmóntalo antes de clonar."
        )
    if o.es_disco and (o.montajes or o.es_sistema):
        avisar(
            "AVISO: el origen está en uso"
            + (f" ({', '.join(o.montajes)})" if o.montajes else "")
            + ". Si se escribe en él durante la copia, el clon puede quedar "
            "inconsistente. Lo ideal es cerrar todos los programas o clonar "
            "arrancando desde un USB."
        )
    if d.tamano < o.tamano:
        raise ErrorClonado(
            f"El destino ({formato_tamano(d.tamano)}) es más pequeño que el "
            f"origen ({formato_tamano(o.tamano)})."
        )
    return o, d


def nombre_corto(d: Dispositivo) -> str:
    """Nombre que el usuario debe escribir para confirmar (sdb, PhysicalDrive2...)."""
    if ES_WINDOWS and d.es_disco:
        return f"PhysicalDrive{d.disco_fisico}"
    if d.es_disco:
        return os.path.basename(d.ruta)
    return d.ruta


def confirmar(o: Dispositivo, d: Dispositivo, texto_esperado: str) -> bool:
    def linea(etiqueta, x):
        extra = f" - {x.nombre}" if x.nombre else ""
        return f"  {etiqueta}: {x.ruta}  ({formato_tamano(x.tamano)}){extra}"

    print()
    print("=" * 64)
    print(linea("ORIGEN ", o))
    print(linea("DESTINO", d))
    print("=" * 64)
    print("  ¡TODOS LOS DATOS DEL DESTINO SE BORRARÁN DE FORMA PERMANENTE!")
    if d.montajes:
        print(f"  Las unidades {', '.join(d.montajes)} del destino desaparecerán.")
    print()
    respuesta = input(f"Para continuar escribe el nombre del destino ({texto_esperado}): ")
    if d.es_disco and not ES_WINDOWS and respuesta.strip() == d.ruta:
        return True  # también vale la ruta completa (/dev/sdb)
    return respuesta.strip().lower() == texto_esperado.strip().lower()


# ---------------------------------------------------------------------------
# Copia
# ---------------------------------------------------------------------------

class Cancelado(ErrorClonado):
    """El usuario canceló la operación."""

    def __init__(self):
        super().__init__("Operación cancelada por el usuario. "
                         "El destino ha quedado incompleto.")


# al_progresar(fase, hecho, total, velocidad_bytes_por_segundo)
FuncionProgreso = Callable[[str, int, int, float], None]


class Progreso:
    """Notifica el avance como mucho cada 0,25 s y comprueba cancelaciones."""

    def __init__(self, total: int, fase: str,
                 al_progresar: FuncionProgreso | None = None,
                 cancelar: threading.Event | None = None):
        self.total = total
        self.fase = fase
        self.al_progresar = al_progresar
        self.cancelar = cancelar
        self.inicio = time.monotonic()
        self.ultimo = 0.0

    def actualizar(self, hecho: int, forzar: bool = False) -> None:
        if self.cancelar is not None and self.cancelar.is_set():
            raise Cancelado()
        ahora = time.monotonic()
        if self.al_progresar is None or (not forzar and ahora - self.ultimo < 0.25):
            return
        self.ultimo = ahora
        velocidad = hecho / max(ahora - self.inicio, 1e-6)
        self.al_progresar(self.fase, hecho, self.total, velocidad)


def progreso_consola(fase: str, hecho: int, total: int, velocidad: float) -> None:
    pct = 100 * hecho / total if total else 100
    restante = (total - hecho) / velocidad if velocidad else 0
    sys.stderr.write(
        f"\r  {pct:5.1f}%  {formato_tamano(hecho)} / {formato_tamano(total)}  "
        f"{formato_tamano(velocidad)}/s  ETA {formato_tiempo(restante)}   "
    )
    if hecho >= total:
        sys.stderr.write("\n")
    sys.stderr.flush()


def leer_con_rescate(fd: int, posicion: int, longitud: int,
                     malos: list[int]) -> bytes:
    """Lee sector a sector, rellenando con ceros los que fallen."""
    partes = []
    for desp in range(0, longitud, SECTOR):
        n = min(SECTOR, longitud - desp)
        try:
            datos = leer(fd, n, posicion + desp)
            if len(datos) < n:
                datos += b"\0" * (n - len(datos))
        except OSError:
            malos.append((posicion + desp) // SECTOR)
            datos = b"\0" * n
        partes.append(datos)
    return b"".join(partes)


def copiar(origen: str, destino: str, tamano: int, bloque: int,
           ignorar_errores: bool, *, crear_destino: bool = False,
           destino_es_disco: bool = False,
           al_progresar: FuncionProgreso | None = None,
           cancelar: threading.Event | None = None,
           informar: Callable[[str], None] = print) -> tuple[str, list[int]]:
    """Copia `tamano` bytes de origen a destino.

    Devuelve el hash SHA-256 de los datos copiados y la lista de sectores
    ilegibles.
    """
    flags_d = os.O_WRONLY | O_BINARY
    if crear_destino:
        flags_d |= os.O_CREAT | os.O_TRUNC
    fd_o = os.open(origen, os.O_RDONLY | O_BINARY)
    try:
        fd_d = os.open(destino, flags_d, 0o644)
    except OSError:
        os.close(fd_o)
        raise
    hash_ = hashlib.sha256()
    malos: list[int] = []
    progreso = Progreso(tamano, "copiando", al_progresar, cancelar)
    try:
        hecho = 0
        while hecho < tamano:
            n = min(bloque, tamano - hecho)
            try:
                datos = leer(fd_o, n, hecho)
                if len(datos) != n:
                    raise OSError(f"lectura corta en el byte {hecho}")
            except OSError as e:
                if not ignorar_errores:
                    raise ErrorClonado(
                        f"Error de lectura en el byte {hecho} "
                        f"(sector {hecho // SECTOR}): {e}. Activa la opción de "
                        f"ignorar errores para saltar sectores dañados."
                    ) from e
                datos = leer_con_rescate(fd_o, hecho, n, malos)

            hash_.update(datos)
            if destino_es_disco and len(datos) % SECTOR:
                # Los discos solo aceptan escrituras de sectores completos.
                datos += b"\0" * (SECTOR - len(datos) % SECTOR)
            try:
                escribir(fd_d, datos, hecho)
            except OSError as e:
                raise ErrorClonado(f"Error de escritura en el byte {hecho}: {e}") from e
            hecho += n
            progreso.actualizar(hecho)
        progreso.actualizar(hecho, forzar=True)
        informar("  Vaciando cachés al disco (puede tardar)...")
        try:
            os.fsync(fd_d)
        except OSError as e:
            informar(f"  AVISO: no se pudo vaciar la caché: {e}")
    finally:
        os.close(fd_o)
        os.close(fd_d)
    return hash_.hexdigest(), malos


def hash_de(ruta: str, tamano: int, bloque: int,
            al_progresar: FuncionProgreso | None = None,
            cancelar: threading.Event | None = None) -> str:
    hash_ = hashlib.sha256()
    progreso = Progreso(tamano, "verificando", al_progresar, cancelar)
    fd = os.open(ruta, os.O_RDONLY | O_BINARY)
    try:
        hecho = 0
        while hecho < tamano:
            n = min(bloque, tamano - hecho)
            lectura = n + (-n % SECTOR)  # lecturas alineadas a sector
            datos = leer(fd, lectura, hecho)[:n]
            if not datos:
                break
            hash_.update(datos)
            hecho += len(datos)
            progreso.actualizar(hecho)
    finally:
        os.close(fd)
    progreso.actualizar(hecho, forzar=True)
    return hash_.hexdigest()


def soltar_cache(ruta: str) -> None:
    """Descarta la caché de páginas para que la verificación lea del disco."""
    if not hasattr(os, "posix_fadvise"):
        return
    try:
        fd = os.open(ruta, os.O_RDONLY)
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Proceso completo de clonado (lo usan la consola y la interfaz gráfica)
# ---------------------------------------------------------------------------

@dataclass
class Opciones:
    bs: int = BLOQUE_POR_DEFECTO
    verificar: bool = True
    ignorar_errores: bool = False
    log_errores: str | None = None


def realizar_clonado(o: Dispositivo, d: Dispositivo, opc: Opciones, *,
                     crear_destino: bool = False,
                     informar: Callable[[str], None] = print,
                     al_progresar: FuncionProgreso | None = None,
                     cancelar: threading.Event | None = None) -> int:
    """Copia `o` en `d` (ya validados y confirmados).

    Códigos: 0 correcto, 2 falló la verificación, 3 hubo sectores ilegibles.
    Lanza ErrorClonado (o Cancelado) si no se puede completar.
    """
    if ES_WINDOWS and o.es_disco and o.montajes:
        # Escribe al disco los datos pendientes en caché de las unidades del
        # origen, para que la copia sector a sector los incluya.
        letras = ",".join(m.rstrip(":") for m in o.montajes)
        informar(f"Vaciando la caché de escritura de {', '.join(o.montajes)}...")
        try:
            _powershell(f"Write-VolumeCache -DriveLetter {letras}")
        except ErrorClonado as e:
            informar(f"  AVISO: no se pudo vaciar la caché: {e}")

    # En Windows no se puede escribir sobre volúmenes montados: se pone el
    # disco de destino "sin conexión" durante la copia.
    offline = ES_WINDOWS and d.es_disco
    if offline:
        informar(f"Poniendo el disco {d.disco_fisico} sin conexión...")
        _set_disco_offline(int(d.disco_fisico), True)

    codigo = 0
    try:
        informar(f"Copiando {formato_tamano(o.tamano)} de {o.ruta} a {d.ruta}...")
        inicio = time.monotonic()
        hash_copia, malos = copiar(
            o.ruta, d.ruta, o.tamano, opc.bs, opc.ignorar_errores,
            crear_destino=crear_destino, destino_es_disco=d.es_disco,
            al_progresar=al_progresar, cancelar=cancelar, informar=informar,
        )
        duracion = time.monotonic() - inicio
        informar(f"  Copia terminada en {formato_tiempo(duracion)} "
                 f"({formato_tamano(o.tamano / max(duracion, 1e-6))}/s).")
        informar(f"  SHA-256 del origen: {hash_copia}")

        if malos:
            informar(f"  AVISO: {len(malos)} sector(es) ilegible(s) "
                     f"rellenado(s) con ceros.")
            if opc.log_errores:
                with open(opc.log_errores, "w") as f:
                    f.writelines(f"{s}\n" for s in malos)
                informar(f"  Lista de sectores guardada en {opc.log_errores}")
            else:
                informar(f"  Primeros sectores: {malos[:10]}")

        if opc.verificar:
            informar("Verificando el destino...")
            soltar_cache(d.ruta)
            hash_dest = hash_de(d.ruta, o.tamano, opc.bs, al_progresar, cancelar)
            if hash_dest == hash_copia:
                informar("  [OK] Verificación correcta: el destino es idéntico.")
            else:
                informar("  [ERROR] ¡La verificación FALLÓ! El destino no coincide.")
                informar(f"  SHA-256 del destino: {hash_dest}")
                codigo = 2
        if malos and codigo == 0:
            codigo = 3
    finally:
        if offline:
            try:
                _set_disco_offline(int(d.disco_fisico), False)
                informar(f"Disco {d.disco_fisico} puesto en línea de nuevo.")
            except ErrorClonado:
                informar(
                    f"AVISO: Windows no ha podido poner en línea el disco "
                    f"{d.disco_fisico}. Es normal si el disco original sigue "
                    "conectado (ambos tienen la misma firma). Desconecta el "
                    "original o ponlo en línea desde 'Administración de "
                    "discos' (diskmgmt.msc)."
                )

    if not crear_destino and not ES_WINDOWS and d.es_disco:
        subprocess.run(["blockdev", "--rereadpt", d.ruta],
                       capture_output=True, check=False)
    if not crear_destino and d.tamano > o.tamano:
        informar(
            f"Nota: el destino es {formato_tamano(d.tamano - o.tamano)} más "
            "grande que el origen. Ese espacio queda sin asignar.\n"
            + ("  Puedes ampliar la última partición desde 'Administración de "
               "discos' (clic derecho > Extender volumen)."
               if ES_WINDOWS else
               f"  - Si el disco usa GPT: sudo sgdisk -e {d.ruta}\n"
               "  - Después amplía la última partición con gparted o growpart.")
        )
    return codigo


def preparar_imagen(origen: str, archivo: str) -> tuple[Dispositivo, Dispositivo]:
    """Valida un clonado de disco a archivo de imagen nuevo."""
    o = describir(normalizar_ruta(origen))
    if o.es_disco and not es_admin():
        raise ErrorClonado("Se necesitan permisos de administrador.")
    archivo = os.path.abspath(archivo)
    if os.path.normcase(archivo) == os.path.normcase(o.ruta):
        raise ErrorClonado("El origen y el destino son el mismo.")
    return o, Dispositivo(archivo, False, o.tamano, None)


# ---------------------------------------------------------------------------
# Subcomandos
# ---------------------------------------------------------------------------

def cmd_listar(_args) -> int:
    if ES_WINDOWS:
        _listar_windows()
    else:
        _listar_linux()
    return 0


def ejecutar_clonado(origen: str, destino: str, args,
                     crear_destino: bool = False) -> int:
    origen, destino = normalizar_ruta(origen), normalizar_ruta(destino)

    if crear_destino:
        o, d = preparar_imagen(origen, destino)
        if os.path.exists(d.ruta) and not args.si:
            r = input(f"El archivo {d.ruta} ya existe. ¿Sobrescribir? [s/N] ")
            if r.strip().lower() not in ("s", "si", "sí"):
                print("Cancelado.")
                return 1
    else:
        o, d = comprobar_seguridad(origen, destino)
        if not args.si and not confirmar(o, d, nombre_corto(d)):
            print("Cancelado: la confirmación no coincide.")
            return 1

    print()
    mostrar = not args.silencioso and sys.stderr.isatty()
    codigo = realizar_clonado(
        o, d, Opciones(args.bs, args.verificar, args.ignorar_errores,
                       args.log_errores),
        crear_destino=crear_destino,
        al_progresar=progreso_consola if mostrar else None,
    )
    print("\nListo.")
    return codigo


def cmd_clonar(args) -> int:
    return ejecutar_clonado(args.origen, args.destino, args)


def cmd_imagen(args) -> int:
    return ejecutar_clonado(args.origen, args.archivo, args, crear_destino=True)


def cmd_restaurar(args) -> int:
    return ejecutar_clonado(args.archivo, args.destino, args)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def construir_parser() -> argparse.ArgumentParser:
    ej_o, ej_d = (("PhysicalDrive1", "PhysicalDrive2") if ES_WINDOWS
                  else ("/dev/sda", "/dev/sdb"))
    p = argparse.ArgumentParser(
        prog="clonador",
        description="Clona discos duros sector a sector (Windows y Linux).",
    )
    sub = p.add_subparsers(dest="comando", required=True)

    sub.add_parser("listar", help="muestra los discos conectados"
                   ).set_defaults(func=cmd_listar)

    def opciones_copia(sp):
        sp.add_argument("--bs", type=parsear_tamano, default=BLOQUE_POR_DEFECTO,
                        help="tamaño de bloque, p. ej. 1M, 4M (por defecto 4M)")
        sp.add_argument("--verificar", action="store_true",
                        help="relee el destino y compara su SHA-256")
        sp.add_argument("--ignorar-errores", action="store_true",
                        help="rellena con ceros los sectores ilegibles en vez "
                             "de abortar (para discos dañados)")
        sp.add_argument("--log-errores", metavar="ARCHIVO",
                        help="guarda la lista de sectores ilegibles")
        sp.add_argument("--silencioso", action="store_true",
                        help="no mostrar barra de progreso")
        sp.add_argument("-s", "--si", action="store_true",
                        help="no pedir confirmación (¡peligroso!)")

    c = sub.add_parser("clonar", help="clona un disco a otro disco")
    c.add_argument("origen", help=f"disco de origen, p. ej. {ej_o}")
    c.add_argument("destino", help=f"disco de destino, p. ej. {ej_d}")
    opciones_copia(c)
    c.set_defaults(func=cmd_clonar)

    i = sub.add_parser("imagen", help="guarda un disco en un archivo de imagen")
    i.add_argument("origen", help=f"disco de origen, p. ej. {ej_o}")
    i.add_argument("archivo", help="archivo de imagen a crear, p. ej. disco.img")
    opciones_copia(i)
    i.set_defaults(func=cmd_imagen)

    r = sub.add_parser("restaurar", help="escribe un archivo de imagen en un disco")
    r.add_argument("archivo", help="archivo de imagen")
    r.add_argument("destino", help=f"disco de destino, p. ej. {ej_d}")
    opciones_copia(r)
    r.set_defaults(func=cmd_restaurar)
    return p


def main(argv: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = construir_parser().parse_args(argv)
    try:
        return args.func(args)
    except ErrorClonado as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario. El destino quedó incompleto.",
              file=sys.stderr)
        return 130


if __name__ == "__main__":
    if ES_WINDOWS and len(sys.argv) == 1 and getattr(sys, "frozen", False):
        # Doble clic sobre el .exe: mostrar ayuda y no cerrar la ventana.
        construir_parser().print_help()
        input("\nPulsa Intro para salir...")
        sys.exit(0)
    sys.exit(main())
