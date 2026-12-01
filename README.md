# Clonador de discos

Herramienta de línea de comandos para Linux que clona discos duros/SSD
**sector a sector**: copia tabla de particiones, gestor de arranque y datos,
de modo que el disco destino queda arrancable e idéntico al original.

Solo usa la biblioteca estándar de Python 3.9+ y `lsblk` (viene en cualquier
distribución).

> ⚠️ **El destino se borra por completo.** Comprueba los nombres con
> `listar` antes de clonar. El programa pide que escribas la ruta del destino
> para confirmar.

## Uso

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
- Se niega si el destino (o cualquiera de sus particiones) está montado.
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
