"""Maneja la ventana del antivirus como una persona (para pruebas de CI).

Uso: python tests/manejar_antivirus_gui.py CARPETA [carpeta_capturas]
Analiza CARPETA, pone en cuarentena lo detectado y abre la pestaña
Cuarentena. Sale con 0 si detectó algo y lo aisló correctamente.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import antivirus_gui as g  # noqa: E402

carpeta = sys.argv[1]
capturas = sys.argv[2] if len(sys.argv) > 2 else None
resultado = {"codigo": 1}

for nombre in ("showinfo", "showerror", "showwarning"):
    setattr(g.messagebox, nombre, lambda *a, **k: print("DIÁLOGO:", *a))
g.messagebox.askyesno = lambda *a, **k: True

raiz = g.tk.Tk()
raiz.geometry("820x700+20+20")
app = g.Aplicacion(raiz)


def captura(nombre):
    if not capturas:
        return
    raiz.update()
    os.makedirs(capturas, exist_ok=True)
    ruta = os.path.join(capturas, nombre)
    if g.av.ES_WINDOWS:
        from PIL import ImageGrab
        ImageGrab.grab().save(ruta)
    else:
        subprocess.run(["import", "-window", "root", ruta])


def empezar():
    print("Motor:", app.var_info.get())
    captura("1_inicio.png")
    app.analizar([carpeta], carpeta)
    raiz.after(300, esperar)


def esperar():
    if app.ocupado() or app.cola.qsize():
        raiz.after(300, esperar)
        return
    captura("2_resultado.png")
    print("Estado:", app.var_estado.get())
    detectados = len(app.detecciones)
    print("Detecciones:", [(d.amenaza, d.ruta) for d in app.detecciones.values()])
    app.arbol.selection_set(app.arbol.get_children())
    app.actuar("cuarentena")
    app.pestanas.select(1)
    app.cargar_cuarentena()
    aislados = len(app.arbol_c.get_children())
    captura("3_cuarentena.png")
    print("En cuarentena:", aislados)
    print(app.log.get("1.0", "end"))
    if detectados and aislados >= detectados and not app.detecciones:
        resultado["codigo"] = 0
    raiz.destroy()


raiz.after(1200, empezar)
raiz.after(900_000, raiz.destroy)
raiz.mainloop()
sys.exit(resultado["codigo"])
