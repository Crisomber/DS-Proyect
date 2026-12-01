#!/usr/bin/env python3
"""
clonador_gui.py - Interfaz gráfica del clonador de discos (Windows y Linux).

Windows:  doble clic en ClonadorDiscos.exe  (o: python clonador_gui.py)
Linux:    sudo -E python3 clonador_gui.py   (o: python3 clonador_gui.py y
          pulsar "Reiniciar como administrador")
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time

# En un .exe sin consola, stdout/stderr no existen: evitar fallos al imprimir.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # pragma: no cover - depende del sistema
    print("Falta Tkinter. En Debian/Ubuntu instálalo con:\n"
          "    sudo apt install python3-tk\n"
          "En Fedora: sudo dnf install python3-tkinter", file=sys.stderr)
    sys.exit(1)

import clonador as nucleo
from clonador import (Dispositivo, ErrorClonado, Opciones, formato_tamano,
                      formato_tiempo)

MODOS = [
    ("disco", "Disco  →  Disco"),
    ("imagen", "Disco  →  Archivo de imagen"),
    ("restaurar", "Archivo de imagen  →  Disco"),
]
TIPOS_IMAGEN = [("Imágenes de disco", "*.img *.iso *.bin *.dd"),
                ("Todos los archivos", "*.*")]

COLOR_PELIGRO = "#b3261e"
COLOR_OK = "#1b6e3a"
COLOR_TENUE = "#5f6368"


def describir_corto(d: Dispositivo) -> str:
    partes = [d.ruta.replace("\\\\.\\", ""), formato_tamano(d.tamano)]
    if d.nombre:
        partes.append(d.nombre)
    texto = "   ·   ".join(partes)
    if d.montajes:
        texto += f"   [{', '.join(d.montajes)}]"
    if d.es_sistema:
        texto += "   ⚠ SISTEMA"
    return texto


# ---------------------------------------------------------------------------
# Permisos de administrador
# ---------------------------------------------------------------------------

def reiniciar_como_admin() -> bool:
    """Intenta relanzar la aplicación con permisos elevados."""
    if nucleo.ES_WINDOWS:
        import ctypes
        if getattr(sys, "frozen", False):
            programa, params = sys.executable, ""
        else:
            programa = sys.executable
            params = f'"{os.path.abspath(__file__)}"'
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", programa,
                                                params, None, 1)
        return r > 32

    if not shutil.which("pkexec"):
        return False
    if shutil.which("xhost"):
        # Permite a root dibujar ventanas en la sesión gráfica del usuario.
        subprocess.run(["xhost", "+SI:localuser:root"], capture_output=True)
    entorno = [f"{k}={os.environ[k]}" for k in
               ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR")
               if k in os.environ]
    subprocess.Popen(["pkexec", "env", *entorno, sys.executable,
                      os.path.abspath(__file__)])
    return True


# ---------------------------------------------------------------------------
# Selector de origen/destino: lista de discos o archivo
# ---------------------------------------------------------------------------

class Selector(ttk.Frame):
    def __init__(self, padre, app: "Aplicacion", es_destino: bool):
        super().__init__(padre)
        self.app = app
        self.es_destino = es_destino
        self.discos: list[Dispositivo] = []
        self.modo_archivo = False
        self.guardar = False

        self.combo = ttk.Combobox(self, state="readonly", width=70)
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self.app.al_cambiar())
        self.var_archivo = tk.StringVar()
        self.var_archivo.trace_add("write", lambda *_: self.app.al_cambiar())
        self.entrada = ttk.Entry(self, textvariable=self.var_archivo, width=60)
        self.boton = ttk.Button(self, text="Examinar…", command=self.examinar)
        self.detalle = ttk.Label(self, foreground=COLOR_TENUE)
        self.columnconfigure(0, weight=1)

    def configurar(self, modo_archivo: bool, guardar: bool = False) -> None:
        self.modo_archivo, self.guardar = modo_archivo, guardar
        for w in (self.combo, self.entrada, self.boton):
            w.grid_forget()
        if modo_archivo:
            self.entrada.grid(row=0, column=0, sticky="ew")
            self.boton.grid(row=0, column=1, padx=(6, 0))
        else:
            self.combo.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.detalle.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 0))

    def poner_discos(self, discos: list[Dispositivo]) -> None:
        anterior = self.seleccion()
        self.discos = discos
        self.combo["values"] = [describir_corto(d) for d in discos]
        self.combo.set("")
        if anterior is not None:
            for i, d in enumerate(discos):
                if d.ruta == anterior.ruta:
                    self.combo.current(i)

    def seleccion(self) -> Dispositivo | None:
        i = self.combo.current()
        return self.discos[i] if 0 <= i < len(self.discos) else None

    def valor(self) -> str:
        if self.modo_archivo:
            return self.var_archivo.get().strip()
        d = self.seleccion()
        return d.ruta if d else ""

    def examinar(self) -> None:
        if self.guardar:
            ruta = filedialog.asksaveasfilename(
                title="Guardar imagen del disco como…",
                defaultextension=".img", filetypes=TIPOS_IMAGEN)
        else:
            ruta = filedialog.askopenfilename(title="Elegir archivo de imagen",
                                              filetypes=TIPOS_IMAGEN)
        if ruta:
            self.var_archivo.set(ruta)

    def mostrar_detalle(self, texto: str, color: str = COLOR_TENUE) -> None:
        self.detalle.configure(text=texto, foreground=color)

    def habilitar(self, si: bool) -> None:
        estado = "normal" if si else "disabled"
        self.combo.configure(state="readonly" if si else "disabled")
        self.entrada.configure(state=estado)
        self.boton.configure(state=estado)


# ---------------------------------------------------------------------------
# Ventana de confirmación
# ---------------------------------------------------------------------------

class Confirmacion(tk.Toplevel):
    """Pide escribir el nombre del destino antes de borrarlo."""

    def __init__(self, padre, o: Dispositivo, d: Dispositivo, clave: str):
        super().__init__(padre)
        self.title("Confirmar clonado")
        self.resizable(False, False)
        self.transient(padre)
        self.aceptado = False
        self.clave = clave

        marco = ttk.Frame(self, padding=20)
        marco.pack(fill="both", expand=True)
        ttk.Label(marco, text="⚠  Se borrará TODO el contenido del destino",
                  foreground=COLOR_PELIGRO,
                  font=("TkDefaultFont", 13, "bold")).pack(anchor="w")
        ttk.Label(marco, text="Esta acción no se puede deshacer.",
                  foreground=COLOR_TENUE).pack(anchor="w", pady=(2, 14))

        tabla = ttk.Frame(marco)
        tabla.pack(fill="x")
        for fila, (etq, x) in enumerate((("Origen:", o), ("Destino:", d))):
            ttk.Label(tabla, text=etq, font=("TkDefaultFont", 10, "bold")
                      ).grid(row=fila, column=0, sticky="nw", padx=(0, 10), pady=2)
            ttk.Label(tabla, text=describir_corto(x), wraplength=460
                      ).grid(row=fila, column=1, sticky="w", pady=2)
        if d.montajes:
            ttk.Label(marco, text=f"Las unidades {', '.join(d.montajes)} del "
                                  f"destino desaparecerán.",
                      foreground=COLOR_PELIGRO).pack(anchor="w", pady=(10, 0))

        ttk.Label(marco, text=f"Para continuar, escribe  {clave}  abajo:"
                  ).pack(anchor="w", pady=(16, 4))
        self.var = tk.StringVar()
        self.var.trace_add("write", self._validar)
        entrada = ttk.Entry(marco, textvariable=self.var, width=30)
        entrada.pack(anchor="w")

        botones = ttk.Frame(marco)
        botones.pack(fill="x", pady=(18, 0))
        self.btn_ok = ttk.Button(botones, text="Borrar destino y clonar",
                                 style="Peligro.TButton", state="disabled",
                                 command=self._aceptar)
        self.btn_ok.pack(side="right")
        ttk.Button(botones, text="Cancelar", command=self.destroy
                   ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self._aceptar())
        entrada.focus_set()
        self.update_idletasks()
        x = padre.winfo_rootx() + (padre.winfo_width() - self.winfo_width()) // 2
        y = padre.winfo_rooty() + 60
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.grab_set()

    def _coincide(self) -> bool:
        return self.var.get().strip().lower() == self.clave.lower()

    def _validar(self, *_):
        self.btn_ok.configure(state="normal" if self._coincide() else "disabled")

    def _aceptar(self):
        if self._coincide():
            self.aceptado = True
            self.destroy()


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------

class Aplicacion(ttk.Frame):
    def __init__(self, raiz: tk.Tk):
        super().__init__(raiz, padding=18)
        self.raiz = raiz
        self.cola: queue.Queue = queue.Queue()
        self.cancelar = threading.Event()
        self.hilo: threading.Thread | None = None
        self.inicio_fase = 0.0

        raiz.title("Clonador de discos")
        raiz.minsize(720, 600)
        raiz.protocol("WM_DELETE_WINDOW", self.al_cerrar)
        self.pack(fill="both", expand=True)
        self.columnconfigure(1, weight=1)

        estilo = ttk.Style()
        if "clam" in estilo.theme_names() and not nucleo.ES_WINDOWS:
            estilo.theme_use("clam")
        estilo.configure("Titulo.TLabel", font=("TkDefaultFont", 16, "bold"))
        estilo.configure("Grande.TButton", font=("TkDefaultFont", 11, "bold"),
                         padding=(18, 8))
        estilo.configure("Peligro.TButton", foreground=COLOR_PELIGRO)
        estilo.configure("Azul.Horizontal.TProgressbar", background="#1a73e8",
                         troughcolor="#e3e3e3", thickness=18)

        fila = 0
        ttk.Label(self, text="Clonador de discos", style="Titulo.TLabel"
                  ).grid(row=fila, column=0, columnspan=3, sticky="w")
        fila += 1
        ttk.Label(self, text="Copia un disco completo sector a sector: "
                             "particiones, arranque y datos.",
                  foreground=COLOR_TENUE
                  ).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(0, 10))
        fila += 1

        # Aviso de permisos
        self.aviso_admin = ttk.Frame(self)
        if not nucleo.es_admin():
            self.aviso_admin.grid(row=fila, column=0, columnspan=3, sticky="ew",
                                  pady=(0, 10))
            ttk.Label(self.aviso_admin,
                      text="⚠  Sin permisos de administrador no se pueden "
                           "leer ni escribir discos.",
                      foreground=COLOR_PELIGRO).pack(side="left")
            ttk.Button(self.aviso_admin, text="Reiniciar como administrador",
                       command=self.elevar).pack(side="right")
        fila += 1

        # Modo
        ttk.Label(self, text="¿Qué quieres hacer?").grid(
            row=fila, column=0, sticky="nw", padx=(0, 12))
        modos = ttk.Frame(self)
        modos.grid(row=fila, column=1, columnspan=2, sticky="w")
        self.var_modo = tk.StringVar(value="disco")
        for clave, texto in MODOS:
            ttk.Radiobutton(modos, text=texto, value=clave, variable=self.var_modo,
                            command=self.al_cambiar_modo).pack(anchor="w")
        fila += 1

        ttk.Separator(self).grid(row=fila, column=0, columnspan=3, sticky="ew",
                                 pady=12)
        fila += 1

        # Origen y destino
        ttk.Label(self, text="Origen:", font=("TkDefaultFont", 10, "bold")
                  ).grid(row=fila, column=0, sticky="nw", padx=(0, 12), pady=(3, 0))
        self.sel_origen = Selector(self, self, es_destino=False)
        self.sel_origen.grid(row=fila, column=1, columnspan=2, sticky="ew")
        fila += 1
        ttk.Label(self, text="↓", font=("TkDefaultFont", 14)).grid(
            row=fila, column=1, sticky="w", padx=20, pady=2)
        fila += 1
        ttk.Label(self, text="Destino:", font=("TkDefaultFont", 10, "bold")
                  ).grid(row=fila, column=0, sticky="nw", padx=(0, 12), pady=(3, 0))
        self.sel_destino = Selector(self, self, es_destino=True)
        self.sel_destino.grid(row=fila, column=1, columnspan=2, sticky="ew")
        fila += 1
        self.btn_actualizar = ttk.Button(self, text="⟳  Actualizar lista de discos",
                                         command=self.cargar_discos)
        self.btn_actualizar.grid(row=fila, column=1, sticky="w", pady=(8, 0))
        fila += 1

        # Opciones
        opciones = ttk.LabelFrame(self, text="Opciones", padding=(10, 6))
        opciones.grid(row=fila, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        self.var_verificar = tk.BooleanVar(value=True)
        self.var_ignorar = tk.BooleanVar(value=False)
        self.chk_verificar = ttk.Checkbutton(
            opciones, variable=self.var_verificar,
            text="Comprobar al terminar que la copia es idéntica (recomendado)")
        self.chk_verificar.pack(anchor="w")
        self.chk_ignorar = ttk.Checkbutton(
            opciones, variable=self.var_ignorar,
            text="Continuar si hay sectores dañados (los rellena con ceros)")
        self.chk_ignorar.pack(anchor="w")
        fila += 1

        # Botones de acción
        acciones = ttk.Frame(self)
        acciones.grid(row=fila, column=0, columnspan=3, sticky="ew", pady=(16, 8))
        self.btn_clonar = ttk.Button(acciones, text="Clonar", style="Grande.TButton",
                                     command=self.iniciar)
        self.btn_clonar.pack(side="left")
        self.btn_cancelar = ttk.Button(acciones, text="Cancelar",
                                       command=self.pedir_cancelacion,
                                       state="disabled")
        self.btn_cancelar.pack(side="left", padx=(10, 0))
        fila += 1

        # Progreso
        self.barra = ttk.Progressbar(self, maximum=1000, style="Azul.Horizontal.TProgressbar")
        self.barra.grid(row=fila, column=0, columnspan=3, sticky="ew")
        fila += 1
        self.var_estado = tk.StringVar(value="Elige el origen y el destino.")
        ttk.Label(self, textvariable=self.var_estado).grid(
            row=fila, column=0, columnspan=3, sticky="w", pady=(4, 8))
        fila += 1

        # Registro
        marco_log = ttk.Frame(self)
        marco_log.grid(row=fila, column=0, columnspan=3, sticky="nsew")
        self.rowconfigure(fila, weight=1)
        self.log = tk.Text(marco_log, height=8, wrap="word", state="disabled",
                           font=("TkFixedFont", 9), relief="flat",
                           background="#f4f4f4", borderwidth=6)
        barra_log = ttk.Scrollbar(marco_log, command=self.log.yview)
        self.log.configure(yscrollcommand=barra_log.set)
        self.log.pack(side="left", fill="both", expand=True)
        barra_log.pack(side="right", fill="y")
        self.log.tag_configure("error", foreground=COLOR_PELIGRO)
        self.log.tag_configure("ok", foreground=COLOR_OK)

        self.al_cambiar_modo()
        self.raiz.after(100, self.cargar_discos)
        self.raiz.after(100, self.atender_cola)

    # ----- utilidades -----

    def escribir_log(self, texto: str) -> None:
        etiqueta = ()
        if "[ERROR]" in texto or texto.startswith(("Error", "AVISO", "  AVISO")):
            etiqueta = ("error",)
        elif "[OK]" in texto:
            etiqueta = ("ok",)
        self.log.configure(state="normal")
        self.log.insert("end", texto.rstrip() + "\n", etiqueta)
        self.log.see("end")
        self.log.configure(state="disabled")

    def ocupado(self) -> bool:
        return self.hilo is not None and self.hilo.is_alive()

    def elevar(self) -> None:
        if reiniciar_como_admin():
            self.raiz.destroy()
        else:
            messagebox.showinfo(
                "Permisos de administrador",
                "No se pudo reiniciar automáticamente.\n\nCierra el programa "
                "y ábrelo desde una terminal con:\n\n"
                f"    sudo -E {sys.executable} {os.path.abspath(__file__)}",
                parent=self.raiz)

    # ----- discos y selección -----

    def cargar_discos(self) -> None:
        try:
            self.raiz.configure(cursor="watch")
            self.raiz.update_idletasks()
            discos = nucleo.listar_discos()
        except Exception as e:  # lsblk/PowerShell no disponibles, etc.
            discos = []
            self.escribir_log(f"Error al leer los discos: {e}")
        finally:
            self.raiz.configure(cursor="")
        self.sel_origen.poner_discos(discos)
        # El disco del sistema nunca puede ser destino.
        self.sel_destino.poner_discos([d for d in discos if not d.es_sistema])
        self.al_cambiar()

    def al_cambiar_modo(self) -> None:
        modo = self.var_modo.get()
        self.sel_origen.configurar(modo_archivo=(modo == "restaurar"))
        self.sel_destino.configurar(modo_archivo=(modo == "imagen"),
                                    guardar=(modo == "imagen"))
        self.btn_clonar.configure(text={"disco": "Clonar disco",
                                        "imagen": "Crear imagen",
                                        "restaurar": "Restaurar imagen"}[modo])
        self.al_cambiar()

    def al_cambiar(self) -> None:
        """Actualiza los textos de detalle y valida la selección."""
        if self.ocupado():
            return
        o_txt, d_txt = self.sel_origen.valor(), self.sel_destino.valor()
        tam_o = None

        o = self.sel_origen.seleccion() if not self.sel_origen.modo_archivo else None
        if o:
            extra = " · está en uso, cierra los programas que lo usen" \
                if o.montajes or o.es_sistema else ""
            self.sel_origen.mostrar_detalle(
                f"{formato_tamano(o.tamano)} a copiar{extra}")
            tam_o = o.tamano
        elif self.sel_origen.modo_archivo and o_txt:
            if os.path.isfile(o_txt):
                tam_o = os.path.getsize(o_txt)
                self.sel_origen.mostrar_detalle(f"Imagen de {formato_tamano(tam_o)}")
            else:
                self.sel_origen.mostrar_detalle("El archivo no existe.", COLOR_PELIGRO)
        else:
            self.sel_origen.mostrar_detalle("")

        d = self.sel_destino.seleccion() if not self.sel_destino.modo_archivo else None
        if d:
            if o and d.disco_fisico == o.disco_fisico:
                self.sel_destino.mostrar_detalle(
                    "Es el mismo disco que el origen.", COLOR_PELIGRO)
            elif tam_o is not None and d.tamano < tam_o:
                self.sel_destino.mostrar_detalle(
                    f"Demasiado pequeño: faltan {formato_tamano(tam_o - d.tamano)}.",
                    COLOR_PELIGRO)
            else:
                self.sel_destino.mostrar_detalle(
                    "Se borrará todo su contenido.", COLOR_PELIGRO)
        elif self.sel_destino.modo_archivo:
            self.sel_destino.mostrar_detalle(
                "Necesitas tanto espacio libre como el tamaño del disco."
                if d_txt else "")
        else:
            self.sel_destino.mostrar_detalle(
                "Los discos del sistema no aparecen aquí: nunca se pueden "
                "sobrescribir.")

        self.btn_clonar.configure(state="normal" if o_txt and d_txt else "disabled")

    # ----- clonado -----

    def iniciar(self) -> None:
        modo = self.var_modo.get()
        origen, destino = self.sel_origen.valor(), self.sel_destino.valor()
        avisos: list[str] = []
        try:
            if modo == "imagen":
                o, d = nucleo.preparar_imagen(origen, destino)
                # El diálogo "Guardar como" ya preguntó si sobrescribir.
                if not messagebox.askokcancel(
                        "Crear imagen",
                        f"Se copiará {o.ruta} ({formato_tamano(o.tamano)}) "
                        f"en el archivo:\n\n{d.ruta}", parent=self.raiz):
                    return
            else:
                o, d = nucleo.comprobar_seguridad(origen, destino, avisar=avisos.append)
                for a in avisos:
                    self.escribir_log(a)
                dlg = Confirmacion(self.raiz, o, d, nucleo.nombre_corto(d))
                self.raiz.wait_window(dlg)
                if not dlg.aceptado:
                    self.var_estado.set("Cancelado.")
                    return
        except ErrorClonado as e:
            messagebox.showerror("No se puede clonar", str(e), parent=self.raiz)
            return

        opciones = Opciones(verificar=self.var_verificar.get(),
                            ignorar_errores=self.var_ignorar.get())
        self.cancelar.clear()
        self.poner_ocupado(True)
        self.barra["value"] = 0
        self.escribir_log("-" * 60)
        self.hilo = threading.Thread(
            target=self.trabajo, args=(o, d, opciones, modo == "imagen"),
            daemon=True)
        self.hilo.start()

    def trabajo(self, o, d, opciones, crear_destino) -> None:
        """Se ejecuta en un hilo aparte; se comunica con la ventana por la cola."""
        try:
            codigo = nucleo.realizar_clonado(
                o, d, opciones, crear_destino=crear_destino,
                informar=lambda m: self.cola.put(("log", m)),
                al_progresar=lambda *a: self.cola.put(("progreso", a)),
                cancelar=self.cancelar,
            )
            self.cola.put(("fin", codigo))
        except nucleo.Cancelado as e:
            self.cola.put(("cancelado", str(e)))
        except ErrorClonado as e:
            self.cola.put(("error", str(e)))
        except Exception as e:  # errores inesperados del sistema
            self.cola.put(("error", f"{type(e).__name__}: {e}"))

    def atender_cola(self) -> None:
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "log":
                    self.escribir_log(dato)
                elif tipo == "progreso":
                    self.mostrar_progreso(*dato)
                else:
                    self.terminar(tipo, dato)
        except queue.Empty:
            pass
        self.raiz.after(100, self.atender_cola)

    def mostrar_progreso(self, fase, hecho, total, velocidad) -> None:
        self.barra["value"] = 1000 * hecho / total if total else 1000
        pct = 100 * hecho / total if total else 100
        restante = (total - hecho) / velocidad if velocidad else 0
        nombre = "Copiando" if fase == "copiando" else "Verificando"
        self.var_estado.set(
            f"{nombre}…  {pct:.1f}%   ·   {formato_tamano(hecho)} de "
            f"{formato_tamano(total)}   ·   {formato_tamano(velocidad)}/s   ·   "
            f"quedan {formato_tiempo(restante)}")

    def terminar(self, tipo: str, dato) -> None:
        self.poner_ocupado(False)
        if tipo == "fin":
            self.barra["value"] = self.barra["maximum"]
            textos = {
                0: ("Clonado completado", "La copia ha terminado correctamente."
                    + (" La verificación confirma que es idéntica."
                       if self.var_verificar.get() else ""), "info"),
                2: ("La verificación falló",
                    "La copia terminó, pero el destino NO es idéntico al "
                    "origen. El disco de destino podría estar defectuoso.", "error"),
                3: ("Completado con sectores dañados",
                    "La copia terminó, pero algunos sectores del origen no se "
                    "pudieron leer y se rellenaron con ceros. Revisa el registro.",
                    "warning"),
            }
            titulo, texto, icono = textos.get(dato, ("Terminado", "", "info"))
            self.var_estado.set(titulo + ".")
            self.escribir_log(("[OK] " if dato == 0 else "[ERROR] ") + titulo)
            getattr(messagebox, {"info": "showinfo", "error": "showerror",
                                 "warning": "showwarning"}[icono])(
                titulo, texto, parent=self.raiz)
            self.cargar_discos()
        else:
            self.escribir_log(f"Error: {dato}")
            self.var_estado.set("Cancelado." if tipo == "cancelado" else "Error.")
            (messagebox.showwarning if tipo == "cancelado" else messagebox.showerror)(
                "Cancelado" if tipo == "cancelado" else "Error", dato,
                parent=self.raiz)

    def poner_ocupado(self, si: bool) -> None:
        self.sel_origen.habilitar(not si)
        self.sel_destino.habilitar(not si)
        for w in (self.btn_actualizar, self.chk_verificar, self.chk_ignorar):
            w.configure(state="disabled" if si else "normal")
        self.btn_clonar.configure(state="disabled" if si else "normal")
        self.btn_cancelar.configure(state="normal" if si else "disabled")
        if not si:
            self.al_cambiar()

    def pedir_cancelacion(self) -> None:
        if self.ocupado() and messagebox.askyesno(
                "Cancelar", "¿Seguro que quieres cancelar?\n\n"
                "El destino quedará incompleto y no se podrá usar.",
                parent=self.raiz):
            self.cancelar.set()
            self.var_estado.set("Cancelando…")

    def al_cerrar(self) -> None:
        if self.ocupado():
            if not messagebox.askyesno(
                    "Salir", "Hay un clonado en curso. Si sales, se cancelará "
                    "y el destino quedará incompleto.\n\n¿Salir igualmente?",
                    parent=self.raiz):
                return
            self.cancelar.set()
            self.hilo.join(timeout=30)  # deja que el disco vuelva a estar en línea
        self.raiz.destroy()


def main() -> None:
    if nucleo.ES_WINDOWS:
        try:  # texto nítido en pantallas con escalado
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    raiz = tk.Tk()
    Aplicacion(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
