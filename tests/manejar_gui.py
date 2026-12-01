"""Maneja la interfaz gráfica como lo haría una persona (para pruebas de CI).

Uso: python tests/manejar_gui.py ORIGEN DESTINO [carpeta_capturas]
Elige los discos, pulsa Clonar, escribe la confirmación y espera al final.
Sale con código 0 si el clonado se completó y verificó.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clonador_gui as g  # noqa: E402

origen, destino = sys.argv[1], sys.argv[2]
capturas = sys.argv[3] if len(sys.argv) > 3 else None
resultado = {"codigo": 1}

raiz = g.tk.Tk()
raiz.geometry("800x720+20+20")
app = g.Aplicacion(raiz)
for nombre in ("showinfo", "showerror", "showwarning"):
    setattr(g.messagebox, nombre, lambda *a, **k: print("DIÁLOGO:", *a))


def captura(nombre):
    if not capturas:
        return
    raiz.update()
    os.makedirs(capturas, exist_ok=True)
    ruta = os.path.join(capturas, nombre)
    if g.nucleo.ES_WINDOWS:
        from PIL import ImageGrab
        ImageGrab.grab().save(ruta)
    else:
        subprocess.run(["import", "-window", "root", ruta])


def coincide(d, texto):
    return d.ruta == texto or d.ruta.lower().endswith("\\" + texto.lower())


def elegir(selector, texto):
    for i, d in enumerate(selector.discos):
        if coincide(d, texto):
            selector.combo.current(i)
            app.al_cambiar()
            return
    raise SystemExit(f"No aparece {texto} en la lista: "
                     f"{[d.ruta for d in selector.discos]}")


def confirmar():
    dlg = [w for w in raiz.winfo_children() if isinstance(w, g.Confirmacion)][0]
    dlg.var.set(dlg.clave)
    captura("2_confirmacion.png")
    dlg._aceptar()


def empezar():
    print("Discos:", [g.describir_corto(d) for d in app.sel_origen.discos])
    elegir(app.sel_origen, origen)
    elegir(app.sel_destino, destino)
    captura("1_seleccion.png")
    raiz.after(800, confirmar)
    app.iniciar()
    raiz.after(1500, lambda: captura("3_progreso.png"))
    raiz.after(500, esperar)


def esperar():
    if app.ocupado() or app.cola.qsize():
        raiz.after(300, esperar)
        return
    captura("4_final.png")
    print("Estado:", app.var_estado.get())
    print(app.log.get("1.0", "end"))
    if app.var_estado.get() == "Clonado completado.":
        resultado["codigo"] = 0
    raiz.destroy()


raiz.after(1500, empezar)
raiz.after(600_000, raiz.destroy)  # límite de seguridad
raiz.mainloop()
sys.exit(resultado["codigo"])
