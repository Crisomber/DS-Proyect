# Herramientas DS: clonador de discos y antivirus

Dos programas con ventana, para Windows y Linux:

- **Clonador de discos** (`clonador_gui.py` / `ClonadorDiscos.exe`)
- **Antivirus** (`antivirus_gui.py` / `Antivirus.exe`) — ver [más abajo](#antivirus)

---

# Clonador de discos

Herramienta de línea de comandos para **Windows y Linux** que clona discos duros/SSD
**sector a sector**: copia tabla de particiones, gestor de arranque y datos,
de modo que el disco destino queda arrancable e idéntico al original.

Solo usa la biblioteca estándar de Python 3.9+ (en Linux, también `lsblk`).

> ⚠️ **El destino se borra por completo.** Comprueba los nombres con
> `listar` antes de clonar. El programa pide que escribas la ruta del destino
> para confirmar.

## Interfaz gráfica (la forma más fácil)

![Ventana del clonador](docs/captura.png)

1. Elige qué quieres hacer: **Disco → Disco**, **Disco → Archivo de imagen**
   o **Archivo de imagen → Disco**.
2. Elige el **origen** y el **destino** en las listas. Cada disco aparece con
   su tamaño, modelo y letras de unidad. El disco del sistema nunca aparece
   como destino.
3. Pulsa **Clonar**. Para confirmar, escribe el nombre del disco destino
   (p. ej. `PhysicalDrive2` o `sdb`).
4. Verás la barra de progreso con velocidad y tiempo restante. Puedes
   **Cancelar** en cualquier momento.

### Windows

Descarga `ClonadorDiscos.exe` (pestaña **Actions** del repositorio → última
ejecución correcta → artefacto `clonador-windows`, viene en un .zip) y haz
doble clic. Windows pedirá permiso de administrador. No hace falta instalar
Python.

> Windows SmartScreen puede avisar de que la aplicación no está firmada:
> pulsa *Más información → Ejecutar de todas formas*.

### Linux

```bash
git clone https://github.com/Crisomber/DS-Proyect.git
cd DS-Proyect
sudo apt install python3-tk        # Fedora: sudo dnf install python3-tkinter
python3 clonador_gui.py            # pulsa "Reiniciar como administrador"
# o directamente:  sudo -E python3 clonador_gui.py
```

## Línea de comandos

También se puede usar todo desde la terminal con `clonador.py`
(o `clonador.exe` en Windows).

### Windows

1. Usa `clonador.exe` (viene junto a `ClonadorDiscos.exe`), o instala
   Python y usa `python clonador.py` en lugar de `clonador.exe`.
2. Abre **PowerShell o Símbolo del sistema como administrador**
   (clic derecho → *Ejecutar como administrador*).
3. Ejecuta:

```powershell
# Ver los discos: número, tamaño, modelo, letras de unidad y cuál es el del sistema
.\clonador.exe listar

# Clonar el disco 1 en el disco 2 y verificar
.\clonador.exe clonar PhysicalDrive1 PhysicalDrive2 --verificar

# Guardar un disco en un archivo y restaurarlo después
.\clonador.exe imagen PhysicalDrive1 D:\copia.img --verificar
.\clonador.exe restaurar D:\copia.img PhysicalDrive2 --verificar
```

Detalles de Windows:

- Los discos se indican como `PhysicalDriveN` (el número que aparece en
  `listar` y en *Administración de discos*).
- Durante la copia, el disco destino se pone **sin conexión** (sus letras de
  unidad desaparecen) y al acabar se vuelve a poner en línea.
- Si al terminar el original sigue conectado, Windows puede dejar el clon sin
  conexión por "conflicto de firma" (los dos discos son idénticos). Es
  normal: desconecta el original o ponlo en línea desde `diskmgmt.msc`.
- Para clonar el disco donde está Windows (C:), funciona, pero el sistema
  sigue escribiendo mientras se copia. Lo más fiable es cerrar todo o
  arrancar desde un USB de Windows PE/Linux.

### Linux

```bash
# 1. Ver los discos conectados (modelo, tamaño, bus, montajes)
sudo python3 clonador.py listar

# 2. Clonar disco a disco y verificar el resultado
sudo python3 clonador.py clonar /dev/sda /dev/sdb --verificar

# Guardar un disco en un archivo de imagen y restaurarlo después
sudo python3 clonador.py imagen /dev/sda copia.img --verificar
sudo python3 clonador.py restaurar copia.img /dev/sdb --verificar

# Disco con sectores dañados: rellenar con ceros los ilegibles y guardar la lista
sudo python3 clonador.py clonar /dev/sda /dev/sdb --ignorar-errores --log-errores malos.txt
```

Opciones comunes: `--bs 4M` (tamaño de bloque), `--verificar`,
`--ignorar-errores`, `--log-errores ARCHIVO`, `--silencioso`, `-s/--si`
(sin confirmación, peligroso).

Códigos de salida: `0` correcto · `1` error o cancelado · `2` falló la
verificación · `3` copiado, pero con sectores ilegibles.

## Controles de seguridad

- Se niega si origen y destino son el mismo o están en el mismo disco físico.
- Se niega a sobrescribir el disco del sistema operativo en uso.
- Linux: se niega si el destino (o cualquiera de sus particiones) está montado.
  Windows: pone el destino sin conexión durante la copia.
- Se niega si el destino es más pequeño que el origen.
- Avisa si el origen está montado (lo ideal es clonar desde un USB live).
- Pide confirmación escribiendo la ruta exacta del destino.

## Consejos

- Clona con el sistema de origen apagado, arrancando desde un USB live.
- Si el destino es más grande y el disco usa GPT, ejecuta después
  `sudo sgdisk -e /dev/sdX` para mover la cabecera GPT de respaldo al final,
  y amplía la última partición con GParted o `growpart` + `resize2fs`.
- No conectes el original y el clon a la vez al arrancar: tienen los mismos
  UUID y el sistema podría montar el que no toca.

## Pruebas

```bash
python3 -m pytest tests
```

La integración continua (`.github/workflows/pruebas.yml`) ejecuta las pruebas
en Linux y Windows, clona de verdad un disco virtual VHD a otro en Windows y
genera `clonador.exe`.

---

# Antivirus

![Ventana del antivirus](docs/antivirus.png)

Detector de virus con ventana. **No trae una base de virus propia**: usa
motores antivirus reales, cuyas bases tienen millones de firmas que se
actualizan a diario.

| Sistema | Motor | Qué hay que instalar |
|---|---|---|
| Windows | **Microsoft Defender** (incluido en Windows) o ClamAV | Nada |
| Linux | **ClamAV** (gratuito, código abierto) | `sudo apt install clamav clamav-freshclam` |

## Qué hace

- **Análisis rápido**: Descargas, Escritorio, Documentos, carpetas temporales y
  programas que arrancan con el sistema.
- **Analizar carpeta o disco**: cualquier carpeta, un USB o un disco entero
  (por ejemplo, un disco antes o después de clonarlo).
- **Analizar archivos** sueltos.
- Por cada amenaza: **Poner en cuarentena** (recomendado), **Eliminar** o **Ignorar**.
- **Cuarentena**: los archivos se guardan alterados para que no se puedan
  ejecutar; se pueden **restaurar** si eran un falso positivo.
- **Actualizar firmas** con un botón.

## Uso

**Windows:** abre `Antivirus.exe` (viene en el mismo .zip `clonador-windows`).

**Linux:**

```bash
sudo apt install clamav clamav-freshclam python3-tk
sudo freshclam                     # primera descarga de firmas (unos minutos)
python3 antivirus_gui.py
# Para analizar carpetas del sistema o actualizar firmas desde la ventana:
sudo -E python3 antivirus_gui.py
```

**Consola:**

```bash
python3 antivirus.py motores                 # qué motores hay
python3 antivirus.py rapido --cuarentena     # análisis rápido y aislar
python3 antivirus.py analizar /media/usb     # analizar un USB
python3 antivirus.py cuarentena              # ver archivos aislados
python3 antivirus.py restaurar ID
```

> Para comprobar que funciona sin riesgo, usa el archivo de prueba
> [EICAR](https://www.eicar.org/download-anti-malware-testfile/): es inofensivo
> y todos los antivirus lo detectan a propósito.

Esto **no sustituye** a la protección en tiempo real (Defender en Windows):
analiza cuando tú se lo pides.
