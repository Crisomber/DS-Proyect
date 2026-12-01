#!/usr/bin/env python3
"""
clonador.py - Clonador de discos duros sector a sector para Linux.

Copia el contenido completo de un disco (o partición, o archivo de imagen)
a otro, incluyendo tabla de particiones, gestor de arranque y datos.

Uso rápido:
    sudo python3 clonador.py listar
    sudo python3 clonador.py clonar /dev/sdX /dev/sdY --verificar

ADVERTENCIA: el destino se sobrescribe por completo. Todo lo que contenga
se pierde. Revisa dos veces los nombres de dispositivo antes de confirmar.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import time

SECTOR = 512
BLOQUE_POR_DEFECTO = 4 * 1024 * 1024  # 4 MiB


class ErrorClonado(Exception):
    """Error que impide clonar de forma segura."""


# ---------------------------------------------------------------------------
# Utilidades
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
    if texto and texto[-1] in multiplicadores:
        valor = int(texto[:-1]) * multiplicadores[texto[-1]]
    else:
        valor = int(texto)
    if valor <= 0 or valor % SECTOR:
        raise argparse.ArgumentTypeError(
            f"el tamaño de bloque debe ser múltiplo de {SECTOR} bytes"
        )
    return valor


def es_dispositivo_bloque(ruta: str) -> bool:
    try:
        return stat.S_ISBLK(os.stat(ruta).st_mode)
    except FileNotFoundError:
        return False


def tamano_de(ruta: str) -> int:
    """Tamaño en bytes de un dispositivo de bloques o archivo."""
    fd = os.open(ruta, os.O_RDONLY)
    try:
        return os.lseek(fd, 0, os.SEEK_END)
    finally:
        os.close(fd)


def lsblk(*args: str) -> dict:
    salida = subprocess.run(
        ["lsblk", "--json", "--bytes", *args],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(salida)


# ---------------------------------------------------------------------------
# Comprobaciones de seguridad
# ---------------------------------------------------------------------------

def puntos_de_montaje(ruta: str) -> list[str]:
    """Puntos de montaje del dispositivo y de todas sus particiones."""
    if not es_dispositivo_bloque(ruta):
        return []
    datos = lsblk("-o", "PATH,MOUNTPOINTS", ruta)
    montajes: list[str] = []

    def recorrer(nodos):
        for nodo in nodos:
            montajes.extend(m for m in (nodo.get("mountpoints") or []) if m)
            recorrer(nodo.get("children", []))

    recorrer(datos.get("blockdevices", []))
    return montajes


def disco_padre(ruta: str) -> str:
    """Devuelve el disco completo al que pertenece una partición."""
    if not es_dispositivo_bloque(ruta):
        return os.path.realpath(ruta)
    try:
        padre = subprocess.run(
            ["lsblk", "-no", "PKNAME", ruta],
            check=True, capture_output=True, text=True,
        ).stdout.strip().splitlines()
    except subprocess.CalledProcessError:
        padre = []
    return f"/dev/{padre[0]}" if padre and padre[0] else os.path.realpath(ruta)


def comprobar_seguridad(origen: str, destino: str) -> tuple[int, int]:
    """Valida que la operación sea segura. Devuelve (tam_origen, tam_destino)."""
    origen_real = os.path.realpath(origen)
    destino_real = os.path.realpath(destino)

    if not os.path.exists(origen_real):
        raise ErrorClonado(f"El origen {origen} no existe.")
    if not os.path.exists(destino_real):
        raise ErrorClonado(
            f"El destino {destino} no existe. (Para crear una imagen nueva "
            f"usa el subcomando 'imagen'.)"
        )
    if origen_real == destino_real:
        raise ErrorClonado("El origen y el destino son el mismo.")

    bloque_o = es_dispositivo_bloque(origen_real)
    bloque_d = es_dispositivo_bloque(destino_real)
    if (bloque_o or bloque_d) and os.geteuid() != 0:
        raise ErrorClonado("Se necesitan permisos de root (ejecuta con sudo).")

    if bloque_o and bloque_d:
        if disco_padre(origen_real) == disco_padre(destino_real):
            raise ErrorClonado(
                "El origen y el destino están en el mismo disco físico."
            )

    montajes = puntos_de_montaje(destino_real)
    if montajes:
        raise ErrorClonado(
            f"El destino {destino} (o alguna partición suya) está montado en: "
            f"{', '.join(montajes)}. Desmóntalo antes de clonar."
        )
    if puntos_de_montaje(origen_real):
        print(
            "AVISO: el origen está montado. Si se escribe en él durante la "
            "copia, el clon puede quedar inconsistente. Lo ideal es clonar "
            "con el origen desmontado (por ejemplo, desde un USB live).",
            file=sys.stderr,
        )

    tam_o = tamano_de(origen_real)
    tam_d = tamano_de(destino_real)
    if tam_d < tam_o:
        raise ErrorClonado(
            f"El destino ({formato_tamano(tam_d)}) es más pequeño que el "
            f"origen ({formato_tamano(tam_o)})."
        )
    return tam_o, tam_d


def confirmar(origen: str, destino: str, tam_o: int, tam_d: int) -> bool:
    print()
    print("=" * 64)
    print(f"  ORIGEN : {origen}  ({formato_tamano(tam_o)})")
    print(f"  DESTINO: {destino}  ({formato_tamano(tam_d)})")
    print("=" * 64)
    print("  ¡TODOS LOS DATOS DEL DESTINO SE BORRARÁN DE FORMA PERMANENTE!")
    print()
    respuesta = input(f"Para continuar escribe la ruta del destino ({destino}): ")
    return respuesta.strip() == destino


# ---------------------------------------------------------------------------
# Copia
# ---------------------------------------------------------------------------

class Progreso:
    def __init__(self, total: int, activo: bool = True):
        self.total = total
        self.activo = activo and sys.stderr.isatty()
        self.inicio = time.monotonic()
        self.ultimo = 0.0

    def actualizar(self, hecho: int, forzar: bool = False) -> None:
        ahora = time.monotonic()
        if not self.activo or (not forzar and ahora - self.ultimo < 0.5):
            return
        self.ultimo = ahora
        transcurrido = max(ahora - self.inicio, 1e-6)
        velocidad = hecho / transcurrido
        pct = 100 * hecho / self.total if self.total else 100
        restante = (self.total - hecho) / velocidad if velocidad else 0
        sys.stderr.write(
            f"\r  {pct:5.1f}%  {formato_tamano(hecho)} / "
            f"{formato_tamano(self.total)}  "
            f"{formato_tamano(velocidad)}/s  ETA {formato_tiempo(restante)}   "
        )
        sys.stderr.flush()

    def terminar(self) -> None:
        if self.activo:
            sys.stderr.write("\n")


def leer_con_rescate(fd: int, posicion: int, longitud: int,
                     malos: list[int]) -> bytes:
    """Lee sector a sector, rellenando con ceros los que fallen."""
    partes = []
    for desp in range(0, longitud, SECTOR):
        n = min(SECTOR, longitud - desp)
        try:
            datos = os.pread(fd, n, posicion + desp)
            if len(datos) < n:
                datos += b"\0" * (n - len(datos))
        except OSError:
            malos.append((posicion + desp) // SECTOR)
            datos = b"\0" * n
        partes.append(datos)
    return b"".join(partes)


def copiar(origen: str, destino: str, tamano: int, bloque: int,
           ignorar_errores: bool, mostrar_progreso: bool = True,
           crear_destino: bool = False) -> tuple[str, list[int]]:
    """Copia `tamano` bytes de origen a destino.

    Devuelve el hash SHA-256 de lo escrito y la lista de sectores ilegibles.
    """
    flags_d = os.O_WRONLY
    if crear_destino:
        flags_d |= os.O_CREAT | os.O_TRUNC
    fd_o = os.open(origen, os.O_RDONLY)
    fd_d = os.open(destino, flags_d, 0o644)
    hash_ = hashlib.sha256()
    malos: list[int] = []
    progreso = Progreso(tamano, mostrar_progreso)
    try:
        hecho = 0
        while hecho < tamano:
            n = min(bloque, tamano - hecho)
            try:
                datos = os.pread(fd_o, n, hecho)
                if len(datos) != n:
                    raise OSError(f"lectura corta en el byte {hecho}")
            except OSError as e:
                if not ignorar_errores:
                    raise ErrorClonado(
                        f"Error de lectura en el byte {hecho} "
                        f"(sector {hecho // SECTOR}): {e}. Usa "
                        f"--ignorar-errores para saltar sectores dañados."
                    ) from e
                datos = leer_con_rescate(fd_o, hecho, n, malos)

            escrito = 0
            while escrito < n:
                escrito += os.pwrite(fd_d, datos[escrito:], hecho + escrito)
            hash_.update(datos)
            hecho += n
            progreso.actualizar(hecho)
        progreso.actualizar(hecho, forzar=True)
        progreso.terminar()
        print("  Vaciando cachés al disco (puede tardar)...")
        os.fsync(fd_d)
    finally:
        os.close(fd_o)
        os.close(fd_d)
    return hash_.hexdigest(), malos


def hash_de(ruta: str, tamano: int, bloque: int,
            mostrar_progreso: bool = True) -> str:
    hash_ = hashlib.sha256()
    progreso = Progreso(tamano, mostrar_progreso)
    with open(ruta, "rb", buffering=0) as f:
        hecho = 0
        while hecho < tamano:
            datos = f.read(min(bloque, tamano - hecho))
            if not datos:
                break
            hash_.update(datos)
            hecho += len(datos)
            progreso.actualizar(hecho)
    progreso.actualizar(hecho, forzar=True)
    progreso.terminar()
    return hash_.hexdigest()


def soltar_cache(ruta: str) -> None:
    """Descarta la caché de páginas para que la verificación lea del disco."""
    try:
        fd = os.open(ruta, os.O_RDONLY)
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        finally:
            os.close(fd)
    except (OSError, AttributeError):
        pass


def releer_particiones(ruta: str) -> None:
    if es_dispositivo_bloque(ruta):
        subprocess.run(["blockdev", "--rereadpt", ruta],
                       capture_output=True, check=False)


# ---------------------------------------------------------------------------
# Subcomandos
# ---------------------------------------------------------------------------

def cmd_listar(_args) -> int:
    datos = lsblk("-o", "NAME,PATH,SIZE,TYPE,MODEL,SERIAL,TRAN,RM,MOUNTPOINTS")
    print(f"{'DISPOSITIVO':<16}{'TAMAÑO':>12}  {'TIPO':<6}{'BUS':<6}"
          f"{'MODELO':<26}MONTAJE")

    def imprimir(nodo, nivel=0):
        if nodo.get("type") in ("loop", "rom") and nivel == 0:
            return
        montajes = ", ".join(m for m in (nodo.get("mountpoints") or []) if m)
        nombre = ("  " * nivel + ("└─" if nivel else "") + nodo["path"])
        print(f"{nombre:<16}{formato_tamano(int(nodo['size'] or 0)):>12}  "
              f"{nodo.get('type') or '':<6}{(nodo.get('tran') or ''):<6}"
              f"{(nodo.get('model') or '')[:25]:<26}{montajes}")
        for hijo in nodo.get("children", []):
            imprimir(hijo, nivel + 1)

    for disco in datos.get("blockdevices", []):
        imprimir(disco)
    return 0


def ejecutar_clonado(origen: str, destino: str, args,
                     crear_destino: bool = False) -> int:
    if crear_destino:
        if os.path.exists(destino) and not args.si:
            r = input(f"El archivo {destino} ya existe. ¿Sobrescribir? [s/N] ")
            if r.strip().lower() not in ("s", "si", "sí"):
                print("Cancelado.")
                return 1
        if es_dispositivo_bloque(origen) and os.geteuid() != 0:
            raise ErrorClonado("Se necesitan permisos de root (ejecuta con sudo).")
        tam_o = tamano_de(origen)
        tam_d = tam_o
    else:
        tam_o, tam_d = comprobar_seguridad(origen, destino)
        if not args.si and not confirmar(origen, destino, tam_o, tam_d):
            print("Cancelado: la confirmación no coincide.")
            return 1

    print(f"\nCopiando {formato_tamano(tam_o)} de {origen} a {destino}...")
    inicio = time.monotonic()
    hash_copia, malos = copiar(
        origen, destino, tam_o, args.bs, args.ignorar_errores,
        not args.silencioso, crear_destino,
    )
    duracion = time.monotonic() - inicio
    print(f"  Copia terminada en {formato_tiempo(duracion)} "
          f"({formato_tamano(tam_o / max(duracion, 1e-6))}/s).")
    print(f"  SHA-256 de origen: {hash_copia}")

    if malos:
        print(f"\n  AVISO: {len(malos)} sector(es) ilegible(s) rellenado(s) "
              f"con ceros.")
        if args.log_errores:
            with open(args.log_errores, "w") as f:
                f.writelines(f"{s}\n" for s in malos)
            print(f"  Lista de sectores guardada en {args.log_errores}")
        else:
            print(f"  Primeros sectores: {malos[:10]}")

    codigo = 0
    if args.verificar:
        print("\nVerificando el destino...")
        soltar_cache(destino)
        hash_dest = hash_de(destino, tam_o, args.bs, not args.silencioso)
        if hash_dest == hash_copia:
            print("  ✔ Verificación correcta: el destino es idéntico.")
        else:
            print("  ✘ ¡La verificación FALLÓ! El destino no coincide.")
            print(f"    SHA-256 del destino: {hash_dest}")
            codigo = 2

    if not crear_destino:
        releer_particiones(destino)
        if tam_d > tam_o:
            print(
                f"\nNota: el destino es {formato_tamano(tam_d - tam_o)} más "
                "grande que el origen. Ese espacio queda sin asignar.\n"
                "  - Si el disco usa GPT, mueve la cabecera de respaldo al "
                f"final con:  sudo sgdisk -e {destino}\n"
                "  - Después puedes ampliar la última partición con gparted "
                "o growpart + resize2fs."
            )
    if malos and codigo == 0:
        codigo = 3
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
    p = argparse.ArgumentParser(
        prog="clonador",
        description="Clona discos duros sector a sector (Linux).",
    )
    sub = p.add_subparsers(dest="comando", required=True)

    sub.add_parser("listar", help="muestra los discos conectados"
                   ).set_defaults(func=cmd_listar)

    def opciones_copia(sp, confirmacion=True):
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
        if confirmacion:
            sp.add_argument("-s", "--si", action="store_true",
                            help="no pedir confirmación (¡peligroso!)")

    c = sub.add_parser("clonar", help="clona un disco a otro disco")
    c.add_argument("origen", help="disco de origen, p. ej. /dev/sda")
    c.add_argument("destino", help="disco de destino, p. ej. /dev/sdb")
    opciones_copia(c)
    c.set_defaults(func=cmd_clonar)

    i = sub.add_parser("imagen", help="guarda un disco en un archivo de imagen")
    i.add_argument("origen", help="disco de origen, p. ej. /dev/sda")
    i.add_argument("archivo", help="archivo de imagen a crear, p. ej. disco.img")
    opciones_copia(i)
    i.set_defaults(func=cmd_imagen)

    r = sub.add_parser("restaurar", help="escribe un archivo de imagen en un disco")
    r.add_argument("archivo", help="archivo de imagen")
    r.add_argument("destino", help="disco de destino, p. ej. /dev/sdb")
    opciones_copia(r)
    r.set_defaults(func=cmd_restaurar)
    return p


def main(argv: list[str] | None = None) -> int:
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
    sys.exit(main())
