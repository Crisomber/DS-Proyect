#!/usr/bin/env python3
"""
antivirus_gui.py - Interfaz gráfica del detector de virus (Windows y Linux).

Windows:  doble clic en Antivirus.exe   (o: python antivirus_gui.py)
Linux:    python3 antivirus_gui.py      (sudo -E para analizar carpetas del
          sistema o actualizar firmas)
"""

from __future__ import annotations

import os
import queue
import sys
import threading

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # pragma: no cover
    print("Falta Tkinter. En Debian/Ubuntu/Kali instálalo con:\n"
          "    sudo apt install python3-tk", file=sys.stderr)
    sys.exit(1)

import antivirus as av

COLOR_PELIGRO = "#b3261e"
COLOR_OK = "#1b6e3a"
COLOR_TENUE = "#5f6368"


class Aplicacion(ttk.Frame):
    def __init__(self, raiz: tk.Tk):
        super().__init__(raiz, padding=18)
        self.raiz = raiz
        self.cola: queue.Queue = queue.Queue()
        self.cancelar = threading.Event()
        self.hilo: threading.Thread | None = None
        self.cuarentena = av.Cuarentena()
        self.motores = av.motores_disponibles()
        self.detecciones: dict[str, av.Deteccion] = {}

        raiz.title("Antivirus")
        raiz.minsize(760, 620)
        raiz.protocol("WM_DELETE_WINDOW", self.al_cerrar)
        self.pack(fill="both", expand=True)

        estilo = ttk.Style()
        if "clam" in estilo.theme_names() and not av.ES_WINDOWS:
            estilo.theme_use("clam")
        estilo.configure("Titulo.TLabel", font=("TkDefaultFont", 16, "bold"))
        estilo.configure("Grande.TButton", font=("TkDefaultFont", 11, "bold"),
                         padding=(14, 8))
        estilo.configure("Azul.Horizontal.TProgressbar", background="#1a73e8",
                         troughcolor="#e3e3e3", thickness=18)
        estilo.configure("Treeview", rowheight=24)

        # Cabecera
        cab = ttk.Frame(self)
        cab.pack(fill="x")
        ttk.Label(cab, text="Antivirus", style="Titulo.TLabel").pack(side="left")
        self.btn_actualizar = ttk.Button(cab, text="⟳  Actualizar firmas",
                                         command=self.actualizar_firmas)
        self.btn_actualizar.pack(side="right")
        self.var_motor = tk.StringVar()
        self.combo_motor = ttk.Combobox(cab, state="readonly", width=20,
                                        textvariable=self.var_motor,
                                        values=[m.nombre for m in self.motores])
        if self.motores:
            self.combo_motor.current(0)
            self.combo_motor.bind("<<ComboboxSelected>>", lambda _e: self.mostrar_motor())
            self.combo_motor.pack(side="right", padx=8)
            ttk.Label(cab, text="Motor:").pack(side="right")
        self.var_info = tk.StringVar()
        ttk.Label(self, textvariable=self.var_info, foreground=COLOR_TENUE,
                  wraplength=700, justify="left").pack(anchor="w", pady=(2, 10))

        if not self.motores:
            aviso = ttk.LabelFrame(self, text="No hay ningún motor antivirus",
                                   padding=10)
            aviso.pack(fill="x", pady=(0, 10))
            ttk.Label(aviso, text=av.instrucciones_instalacion(),
                      foreground=COLOR_PELIGRO, justify="left",
                      font=("TkFixedFont", 9)).pack(anchor="w")
            ttk.Label(aviso, text="Después, cierra y vuelve a abrir este programa."
                      ).pack(anchor="w", pady=(6, 0))
            self.btn_actualizar.configure(state="disabled")

        pestanas = ttk.Notebook(self)
        pestanas.pack(fill="both", expand=True)
        self.pestanas = pestanas
        pestanas.add(self._pestana_analisis(pestanas), text="  Analizar  ")
        pestanas.add(self._pestana_cuarentena(pestanas), text="  Cuarentena  ")
        pestanas.bind("<<NotebookTabChanged>>", lambda _e: self.cargar_cuarentena())

        self.mostrar_motor()
        self.poner_ocupado(False)
        self.raiz.after(100, self.atender_cola)

    # ----- construcción -----

    def _pestana_analisis(self, padre) -> ttk.Frame:
        f = ttk.Frame(padre, padding=12)
        botones = ttk.Frame(f)
        botones.pack(fill="x")
        self.btn_rapido = ttk.Button(botones, text="Análisis rápido",
                                     style="Grande.TButton",
                                     command=lambda: self.analizar(
                                         av.rutas_analisis_rapido(), "rápido"))
        self.btn_rapido.pack(side="left")
        self.btn_carpeta = ttk.Button(botones, text="Analizar carpeta o disco…",
                                      command=self.elegir_carpeta)
        self.btn_carpeta.pack(side="left", padx=(10, 0))
        self.btn_archivo = ttk.Button(botones, text="Analizar archivos…",
                                      command=self.elegir_archivos)
        self.btn_archivo.pack(side="left", padx=(10, 0))
        self.btn_cancelar = ttk.Button(botones, text="Cancelar",
                                       command=self.pedir_cancelacion)
        self.btn_cancelar.pack(side="right")

        ttk.Label(f, text="El análisis rápido revisa Descargas, Escritorio, "
                          "Documentos, temporales y programas de inicio.",
                  foreground=COLOR_TENUE).pack(anchor="w", pady=(6, 10))

        self.barra = ttk.Progressbar(f, maximum=1000,
                                     style="Azul.Horizontal.TProgressbar")
        self.barra.pack(fill="x")
        self.var_estado = tk.StringVar(value="Listo para analizar.")
        ttk.Label(f, textvariable=self.var_estado).pack(anchor="w", pady=(4, 0))
        self.var_actual = tk.StringVar()
        ttk.Label(f, textvariable=self.var_actual, foreground=COLOR_TENUE
                  ).pack(anchor="w", pady=(0, 8))

        self.var_titulo_det = tk.StringVar(value="Amenazas encontradas")
        marco = ttk.LabelFrame(f, padding=8)
        marco.configure(labelwidget=ttk.Label(f, textvariable=self.var_titulo_det,
                                              font=("TkDefaultFont", 10, "bold")))
        marco.pack(fill="both", expand=True)
        self.arbol = ttk.Treeview(marco, columns=("amenaza", "archivo", "carpeta"),
                                  show="headings", height=6, selectmode="extended")
        for col, texto, ancho in (("amenaza", "Amenaza", 210), ("archivo", "Archivo", 180),
                                  ("carpeta", "Carpeta", 280)):
            self.arbol.heading(col, text=texto)
            self.arbol.column(col, width=ancho, stretch=(col == "carpeta"))
        self.arbol.tag_configure("virus", foreground=COLOR_PELIGRO)
        self.arbol.pack(fill="both", expand=True)
        acciones = ttk.Frame(marco)
        acciones.pack(fill="x", pady=(8, 0))
        self.btn_aislar = ttk.Button(acciones, text="Poner en cuarentena",
                                     command=lambda: self.actuar("cuarentena"))
        self.btn_aislar.pack(side="left")
        self.btn_eliminar = ttk.Button(acciones, text="Eliminar",
                                       command=lambda: self.actuar("eliminar"))
        self.btn_eliminar.pack(side="left", padx=(8, 0))
        self.btn_ignorar = ttk.Button(acciones, text="Ignorar",
                                      command=lambda: self.actuar("ignorar"))
        self.btn_ignorar.pack(side="left", padx=(8, 0))
        ttk.Button(acciones, text="Seleccionar todo",
                   command=lambda: self.arbol.selection_set(self.arbol.get_children())
                   ).pack(side="right")

        self.log = tk.Text(f, height=5, wrap="word", state="disabled",
                           font=("TkFixedFont", 9), relief="flat",
                           background="#f4f4f4", borderwidth=6)
        self.log.pack(fill="x", pady=(10, 0))
        self.log.tag_configure("error", foreground=COLOR_PELIGRO)
        self.log.tag_configure("ok", foreground=COLOR_OK)
        return f

    def _pestana_cuarentena(self, padre) -> ttk.Frame:
        f = ttk.Frame(padre, padding=12)
        ttk.Label(f, text="Los archivos en cuarentena están aislados y no se "
                          "pueden ejecutar. Puedes devolverlos a su sitio si "
                          "estás seguro de que no son peligrosos.",
                  foreground=COLOR_TENUE, wraplength=680, justify="left"
                  ).pack(anchor="w", pady=(0, 8))
        self.arbol_c = ttk.Treeview(f, columns=("fecha", "amenaza", "ruta"),
                                    show="headings", selectmode="extended")
        for col, texto, ancho in (("fecha", "Fecha", 140), ("amenaza", "Amenaza", 220),
                                  ("ruta", "Ubicación original", 360)):
            self.arbol_c.heading(col, text=texto)
            self.arbol_c.column(col, width=ancho, stretch=(col == "ruta"))
        self.arbol_c.pack(fill="both", expand=True)
        b = ttk.Frame(f)
        b.pack(fill="x", pady=(8, 0))
        ttk.Button(b, text="Restaurar", command=self.restaurar).pack(side="left")
        ttk.Button(b, text="Borrar definitivamente", command=self.borrar_aislados
                   ).pack(side="left", padx=(8, 0))
        ttk.Label(b, text=f"Carpeta: {self.cuarentena.carpeta}",
                  foreground=COLOR_TENUE).pack(side="right")
        return f

    # ----- utilidades -----

    def motor(self) -> av.Motor | None:
        i = self.combo_motor.current() if self.motores else -1
        return self.motores[i] if 0 <= i < len(self.motores) else None

    def mostrar_motor(self) -> None:
        m = self.motor()
        if not m:
            self.var_info.set("Sin motor antivirus: no se puede analizar.")
            return
        texto = m.version() or m.nombre
        if isinstance(m, av.MotorClamAV) and not m.tiene_firmas():
            texto += "  ·  ⚠ sin base de firmas: pulsa 'Actualizar firmas'"
        self.var_info.set(f"Usando {texto}")

    def escribir_log(self, texto: str) -> None:
        etiqueta = ()
        if texto.lstrip().startswith(("Error", "AVISO", "[VIRUS]")):
            etiqueta = ("error",)
        elif texto.startswith("[OK]"):
            etiqueta = ("ok",)
        self.log.configure(state="normal")
        self.log.insert("end", texto.rstrip() + "\n", etiqueta)
        self.log.see("end")
        self.log.configure(state="disabled")

    def ocupado(self) -> bool:
        return self.hilo is not None and self.hilo.is_alive()

    def poner_ocupado(self, si: bool) -> None:
        hay_motor = self.motor() is not None
        for w in (self.btn_rapido, self.btn_carpeta, self.btn_archivo,
                  self.btn_actualizar):
            w.configure(state="normal" if (hay_motor and not si) else "disabled")
        self.combo_motor.configure(state="disabled" if si else "readonly")
        self.btn_cancelar.configure(state="normal" if si else "disabled")
        for w in (self.btn_aislar, self.btn_eliminar, self.btn_ignorar):
            w.configure(state="disabled" if si else "normal")

    def lanzar(self, objetivo, *args) -> None:
        self.cancelar.clear()
        self.poner_ocupado(True)
        self.hilo = threading.Thread(target=objetivo, args=args, daemon=True)
        self.hilo.start()

    # ----- análisis -----

    def elegir_carpeta(self) -> None:
        ruta = filedialog.askdirectory(title="Elegir carpeta, disco o USB a analizar",
                                       mustexist=True)
        if ruta:
            self.analizar([ruta], ruta)

    def elegir_archivos(self) -> None:
        rutas = filedialog.askopenfilenames(title="Elegir archivos a analizar")
        if rutas:
            self.analizar(list(rutas), f"{len(rutas)} archivo(s)")

    def analizar(self, rutas: list[str], descripcion: str) -> None:
        motor = self.motor()
        if not motor or not rutas:
            return
        self.arbol.delete(*self.arbol.get_children())
        self.detecciones.clear()
        self.var_titulo_det.set("Amenazas encontradas")
        self.barra.configure(mode="determinate")
        self.barra["value"] = 0
        self.escribir_log("-" * 60)
        self.escribir_log(f"Análisis {descripcion} con {motor.nombre}")
        self.var_estado.set("Preparando…")
        self.lanzar(self._trabajo_analisis, motor, rutas)

    def _trabajo_analisis(self, motor: av.Motor, rutas: list[str]) -> None:
        try:
            res = motor.escanear(
                rutas,
                al_progresar=lambda *a: self.cola.put(("progreso", a)),
                al_detectar=lambda d: self.cola.put(("deteccion", d)),
                informar=lambda m: self.cola.put(("log", m)),
                cancelar=self.cancelar,
            )
            self.cola.put(("fin_analisis", res))
        except av.ErrorAntivirus as e:
            self.cola.put(("error", str(e)))
        except Exception as e:
            self.cola.put(("error", f"{type(e).__name__}: {e}"))

    def mostrar_progreso(self, hecho: int, total: int | None, ruta: str) -> None:
        if total:
            self.barra.configure(mode="determinate")
            self.barra.stop()
            self.barra["value"] = 1000 * hecho / total
            self.var_estado.set(f"Analizando…  {hecho:,} de {total:,} archivos"
                                .replace(",", "."))
        else:
            if str(self.barra.cget("mode")) != "indeterminate":
                self.barra.configure(mode="indeterminate")
                self.barra.start(15)
            self.var_estado.set("Analizando…")
        if ruta:
            corta = ruta if len(ruta) < 95 else "…" + ruta[-94:]
            self.var_actual.set(corta)

    def agregar_deteccion(self, d: av.Deteccion) -> None:
        iid = self.arbol.insert("", "end", tags=("virus",), values=(
            d.amenaza, os.path.basename(d.ruta), os.path.dirname(d.ruta)))
        self.detecciones[iid] = d
        self.var_titulo_det.set(f"Amenazas encontradas ({len(self.detecciones)})")
        self.escribir_log(f"[VIRUS] {d.amenaza}  ->  {d.ruta}")

    def fin_analisis(self, res: av.Resultado) -> None:
        self.barra.stop()
        self.barra.configure(mode="determinate")
        self.barra["value"] = 1000
        self.var_actual.set("")
        n = len(res.detecciones)
        resumen = (f"{res.analizados:,} archivos analizados en "
                   f"{av.formato_tiempo(res.duracion)}").replace(",", ".")
        if res.errores:
            self.escribir_log(f"AVISO: {len(res.errores)} archivo(s) no se pudieron "
                              "analizar (sin permiso o en uso).")
            for e in res.errores[:5]:
                self.escribir_log("   " + e)
        if res.cancelado:
            self.var_estado.set(f"Cancelado. {resumen}.")
            return
        if n:
            self.var_estado.set(f"⚠  {n} amenaza(s) encontrada(s). {resumen}.")
            self.arbol.selection_set(self.arbol.get_children())
            messagebox.showwarning(
                "Amenazas encontradas",
                f"Se encontraron {n} archivo(s) peligroso(s).\n\nSe recomienda "
                "ponerlos en cuarentena: pulsa 'Poner en cuarentena'.",
                parent=self.raiz)
        else:
            self.var_estado.set(f"✔  No se encontraron amenazas. {resumen}.")
            self.escribir_log("[OK] No se encontraron amenazas.")

    # ----- acciones sobre detecciones -----

    def actuar(self, accion: str) -> None:
        elegidos = [i for i in self.arbol.selection() if i in self.detecciones]
        if not elegidos:
            messagebox.showinfo("Antivirus", "Selecciona primero una o más "
                                "amenazas de la lista.", parent=self.raiz)
            return
        if accion == "eliminar" and not messagebox.askyesno(
                "Eliminar", f"¿Borrar definitivamente {len(elegidos)} archivo(s)?\n\n"
                "No se podrán recuperar.", parent=self.raiz):
            return
        if accion == "ignorar" and not messagebox.askyesno(
                "Ignorar", "Los archivos se quedarán donde están y podrían "
                "seguir siendo peligrosos. ¿Continuar?", parent=self.raiz):
            return
        for iid in elegidos:
            d = self.detecciones[iid]
            try:
                if accion == "cuarentena":
                    a = self.cuarentena.poner(d)
                    self.escribir_log(f"[OK] En cuarentena: {d.ruta}  (id {a.id})")
                elif accion == "eliminar":
                    av.eliminar_archivo(d.ruta)
                    self.escribir_log(f"[OK] Eliminado: {d.ruta}")
                else:
                    self.escribir_log(f"Ignorado: {d.ruta}")
                self.arbol.delete(iid)
                del self.detecciones[iid]
            except av.ErrorAntivirus as e:
                self.escribir_log(f"Error: {e}")
                messagebox.showerror("Error", str(e), parent=self.raiz)
        self.var_titulo_det.set(f"Amenazas encontradas ({len(self.detecciones)})")
        if not self.detecciones:
            self.var_estado.set("✔  Todas las amenazas se han tratado.")

    # ----- cuarentena -----

    def cargar_cuarentena(self) -> None:
        self.arbol_c.delete(*self.arbol_c.get_children())
        for a in self.cuarentena.listar():
            self.arbol_c.insert("", "end", iid=a.id,
                                values=(a.fecha, a.amenaza, a.ruta_original))

    def restaurar(self) -> None:
        elegidos = self.arbol_c.selection()
        if not elegidos:
            return
        if not messagebox.askyesno(
                "Restaurar", "Solo restaura archivos que estés seguro de que "
                "no son peligrosos (por ejemplo, un falso positivo).\n\n"
                "¿Restaurar los archivos seleccionados?", icon="warning",
                parent=self.raiz):
            return
        for id_ in elegidos:
            try:
                ruta = self.cuarentena.restaurar(id_)
                self.escribir_log(f"Restaurado: {ruta}")
            except (av.ErrorAntivirus, OSError) as e:
                messagebox.showerror("Error", str(e), parent=self.raiz)
        self.cargar_cuarentena()

    def borrar_aislados(self) -> None:
        elegidos = self.arbol_c.selection()
        if elegidos and messagebox.askyesno(
                "Borrar", f"¿Borrar definitivamente {len(elegidos)} archivo(s) "
                "de la cuarentena?", parent=self.raiz):
            for id_ in elegidos:
                self.cuarentena.eliminar(id_)
            self.cargar_cuarentena()

    # ----- firmas -----

    def actualizar_firmas(self) -> None:
        motor = self.motor()
        if not motor:
            return
        self.escribir_log("-" * 60)
        self.barra.configure(mode="indeterminate")
        self.barra.start(15)
        self.var_estado.set("Actualizando firmas…")
        self.lanzar(self._trabajo_actualizar, motor)

    def _trabajo_actualizar(self, motor: av.Motor) -> None:
        try:
            ok = motor.actualizar(informar=lambda m: self.cola.put(("log", m)))
            self.cola.put(("fin_actualizar", ok))
        except av.ErrorAntivirus as e:
            self.cola.put(("error", str(e)))

    # ----- bucle de eventos -----

    def atender_cola(self) -> None:
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "log":
                    self.escribir_log(dato)
                elif tipo == "progreso":
                    self.mostrar_progreso(*dato)
                elif tipo == "deteccion":
                    self.agregar_deteccion(dato)
                elif tipo == "fin_analisis":
                    self.poner_ocupado(False)
                    self.fin_analisis(dato)
                elif tipo == "fin_actualizar":
                    self.poner_ocupado(False)
                    self.barra.stop()
                    self.barra.configure(mode="determinate")
                    self.barra["value"] = 0
                    self.mostrar_motor()
                    if dato:
                        self.var_estado.set("✔  Firmas actualizadas.")
                        self.escribir_log("[OK] Firmas actualizadas.")
                    else:
                        self.var_estado.set("No se pudieron actualizar las firmas.")
                        messagebox.showwarning(
                            "Actualizar firmas",
                            "No se pudieron actualizar las firmas. Revisa el "
                            "registro. En Linux abre el programa con:\n\n"
                            "    sudo -E python3 antivirus_gui.py",
                            parent=self.raiz)
                elif tipo == "error":
                    self.poner_ocupado(False)
                    self.barra.stop()
                    self.barra.configure(mode="determinate")
                    self.var_estado.set("Error.")
                    self.escribir_log(f"Error: {dato}")
                    messagebox.showerror("Error", dato, parent=self.raiz)
        except queue.Empty:
            pass
        self.raiz.after(100, self.atender_cola)

    def pedir_cancelacion(self) -> None:
        if self.ocupado():
            self.cancelar.set()
            self.var_estado.set("Cancelando…")

    def al_cerrar(self) -> None:
        if self.ocupado():
            self.cancelar.set()
            self.hilo.join(timeout=5)
        self.raiz.destroy()


def main() -> None:
    if av.ES_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    raiz = tk.Tk()
    Aplicacion(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
