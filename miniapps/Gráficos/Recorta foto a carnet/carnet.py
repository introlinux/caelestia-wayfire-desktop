#!/usr/bin/env python3
"""Recorta fotos a proporción carnet (26 x 32 mm) sin redimensionarlas.

    carnet.py auto   ERRORES  RUTAS...   recorta sin preguntar; avance para zenity
    carnet.py manual RUTAS...            ventana para ajustar el recuadro a mano

RUTAS pueden ser fotos o carpetas (se recorren enteras). Cada recorte se guarda
en una subcarpeta «Carnet» junto a la foto original, que no se toca.
"""
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

PROPORCION = 26 / 32          # ancho / alto de una foto carnet
MARGEN_SOBRE_CABEZA = 0.25    # aire encima del pelo, en fracción del alto de la cara
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}

_l = os.environ.get("LANG", "")
if _l.startswith("es"):
    SUBCARPETA = "Carnet"
    T = dict(titulo="Recorta foto a carnet", guardada="✔ guardada",
             sin_cara="⚠ No se encontró la cara: coloque el recuadro a mano",
             ant="◀ Anterior", sig="Siguiente ▶", menos="− Más pequeño",
             mas="+ Más grande", auto="↺ Automático", guardar="Guardar y siguiente (Intro)",
             ayuda="Arrastre el recuadro para moverlo · Rueda del ratón o +/− para el tamaño · "
                   "Flechas: ajuste fino · Intro: guardar · Esc: salir")
elif _l.startswith("gl"):
    SUBCARPETA = "Carné"
    T = dict(titulo="Recorta foto a carné", guardada="✔ gardada",
             sin_cara="⚠ Non se atopou a cara: coloque o recadro a man",
             ant="◀ Anterior", sig="Seguinte ▶", menos="− Máis pequeno",
             mas="+ Máis grande", auto="↺ Automático", guardar="Gardar e seguinte (Intro)",
             ayuda="Arrastre o recadro para movelo · Roda do rato ou +/− para o tamaño · "
                   "Frechas: axuste fino · Intro: gardar · Esc: saír")
else:
    SUBCARPETA = "ID photo"
    T = dict(titulo="Crop to ID photo", guardada="✔ saved",
             sin_cara="⚠ No face found: place the frame by hand",
             ant="◀ Previous", sig="Next ▶", menos="− Smaller",
             mas="+ Bigger", auto="↺ Automatic", guardar="Save and next (Enter)",
             ayuda="Drag the frame to move it · Mouse wheel or +/− to resize · "
                   "Arrows: fine tuning · Enter: save · Esc: quit")

_cascadas = [cv2.CascadeClassifier(cv2.data.haarcascades + n) for n in
             ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml",
              "haarcascade_profileface.xml")]


def listar(rutas):
    """Fotos de las rutas dadas; las carpetas se recorren saltando los recortes ya hechos."""
    fotos = []
    for r in map(Path, rutas):
        if r.is_dir():
            for raiz, dirs, archivos in os.walk(r):
                dirs[:] = sorted(d for d in dirs if d != SUBCARPETA and not d.startswith("."))
                fotos += [Path(raiz) / a for a in sorted(archivos)
                          if Path(a).suffix.lower() in EXTS]
        elif r.suffix.lower() in EXTS and r.parent.name != SUBCARPETA:
            fotos.append(r)
    return fotos


def abrir(ruta):
    # exif_transpose endereza las fotos verticales de móvil guardadas «tumbadas»
    return ImageOps.exif_transpose(Image.open(ruta)).convert("RGB")


def destino(ruta):
    return ruta.parent / SUBCARPETA / ruta.name


def detectar_cara(gris):
    h, w = gris.shape
    escala = min(1.0, 1200 / max(h, w))   # las fotos de móvil se analizan reducidas: es igual de fiable y mucho más rápido
    peq = cv2.resize(gris, None, fx=escala, fy=escala) if escala < 1 else gris
    minimo = int(min(peq.shape) * 0.08)
    for c in _cascadas:
        caras = c.detectMultiScale(peq, 1.08, 6, minSize=(minimo, minimo))
        if len(caras):
            return [int(v / escala) for v in max(caras, key=lambda r: r[2] * r[3])]
    return None


def techo_cabeza(rgb, fx, fy, fw, fh):
    """Fila donde empieza el pelo, comparando con el color de la pared de arriba."""
    h, w, _ = rgb.shape
    img = rgb.astype(np.int16)
    banda = img[: max(5, h // 20)]
    fondo = np.median(banda.reshape(-1, 3), axis=0)
    ruido = np.percentile(np.abs(banda - fondo).sum(axis=2), 95)
    umbral = max(40, ruido * 2.5)
    x0, x1 = max(0, fx - fw // 6), min(w, fx + fw + fw // 6)
    sup = max(0, int(fy - fh))
    zona = img[sup:fy, x0:x1]
    reserva = max(0, int(fy - fh * 0.45))
    if zona.size == 0:
        return reserva
    filas = np.where((np.abs(zona - fondo).sum(axis=2) > umbral).mean(axis=1) > 0.04)[0]
    return sup + int(filas[0]) if len(filas) else reserva


def ajustar(caja, W, H):
    """Fuerza la proporción carnet y que el recuadro quepa en la foto."""
    x, y, w, h = caja
    h = min(h, H, W / PROPORCION)
    w = h * PROPORCION
    return [min(max(0, x), W - w), min(max(0, y), H - h), w, h]


def recorte_automatico(img):
    """(x, y, ancho, alto), y si se encontró la cara."""
    rgb = np.asarray(img)
    H, W, _ = rgb.shape
    cara = detectar_cara(cv2.equalizeHist(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)))
    if cara is None:
        h = min(H, W / PROPORCION)
        return ajustar([(W - h * PROPORCION) / 2, 0, 0, h], W, H), False
    fx, fy, fw, fh = cara
    arriba = max(0, techo_cabeza(rgb, fx, fy, fw, fh) - fh * MARGEN_SOBRE_CABEZA)
    alto = H - arriba                      # todo el cuerpo que quepa hacia abajo
    return ajustar([fx + fw / 2 - alto * PROPORCION / 2, arriba, 0, alto], W, H), True


def guardar(ruta, img, caja):
    x, y, w, h = (int(round(v)) for v in caja)
    d = destino(ruta)
    d.parent.mkdir(exist_ok=True)
    rec = img.crop((x, y, x + w, y + h))
    if d.suffix.lower() in (".jpg", ".jpeg"):
        rec.save(d, quality=95, subsampling=0)
    else:
        rec.save(d)


def modo_auto(errores, rutas):
    fotos = listar(rutas)
    fallos = []
    for n, ruta in enumerate(fotos, 1):
        print(f"# {ruta.name}", flush=True)
        try:
            img = abrir(ruta)
            caja, ok = recorte_automatico(img)
            if ok:
                guardar(ruta, img, caja)
            else:
                fallos.append(f"{ruta.name}  ({T['sin_cara'].split(':')[0].lstrip('⚠ ')})")
        except Exception:
            fallos.append(ruta.name)
        print(100 * n // len(fotos), flush=True)
    Path(errores).write_text("\n".join(fallos), encoding="utf-8")


def modo_manual(rutas):
    import tkinter as tk
    from PIL import ImageTk

    fotos = listar(rutas)
    if not fotos:
        return
    e = {"i": 0, "img": None, "caja": None, "esc": 1.0, "arr": None, "tk": None, "tkp": None}

    raiz = tk.Tk()
    raiz.title(T["titulo"])
    titulo = tk.Label(raiz, font=("Sans", 12, "bold"), anchor="w")
    titulo.pack(fill="x", padx=8, pady=4)
    cuerpo = tk.Frame(raiz)
    cuerpo.pack()
    lienzo = tk.Canvas(cuerpo, bg="#333", highlightthickness=0, cursor="fleur")
    lienzo.pack(side="left", padx=6, pady=6)
    previa = tk.Label(cuerpo)
    previa.pack(side="left", padx=6)
    botones = tk.Frame(raiz)
    botones.pack(pady=4)
    tk.Label(raiz, fg="#666", text=T["ayuda"]).pack(pady=(0, 6))

    max_w = min(1000, raiz.winfo_screenwidth() - 380)
    max_h = min(650, raiz.winfo_screenheight() - 220)

    def cargar():
        ruta = fotos[e["i"]]
        img = abrir(ruta)
        W, H = img.size
        e["img"], e["esc"] = img, min(max_w / W, max_h / H)
        e["caja"], ok = recorte_automatico(img)
        estado = "   " + T["guardada"] if destino(ruta).exists() else ""
        aviso = "" if ok else "   " + T["sin_cara"]
        titulo.config(text=f"{e['i'] + 1}/{len(fotos)}   {ruta.name}{estado}{aviso}",
                      fg="#000" if ok else "#c62828")
        mini = img.resize((int(W * e["esc"]), int(H * e["esc"])))
        e["tk"] = ImageTk.PhotoImage(mini)
        lienzo.config(width=mini.width, height=mini.height)
        dibujar()

    def dibujar():
        s = e["esc"]
        x, y, w, h = e["caja"]
        lienzo.delete("all")
        lienzo.create_image(0, 0, anchor="nw", image=e["tk"])
        lienzo.create_rectangle(x * s, y * s, (x + w) * s, (y + h) * s, outline="#00e676", width=3)
        rec = e["img"].crop((int(x), int(y), int(x + w), int(y + h)))
        rec.thumbnail((260, 320))
        e["tkp"] = ImageTk.PhotoImage(rec)
        previa.config(image=e["tkp"])

    def mover(dx, dy):
        x, y, w, h = e["caja"]
        e["caja"] = ajustar([x + dx, y + dy, w, h], *e["img"].size)
        dibujar()

    def escalar(f):
        x, y, w, h = e["caja"]
        nh = max(50, h * f)
        nw = nh * PROPORCION
        e["caja"] = ajustar([x + w / 2 - nw / 2, y + h / 2 - nh / 2, nw, nh], *e["img"].size)
        dibujar()

    def arrastrar(ev):
        if e["arr"]:
            s = e["esc"]
            mover((ev.x - e["arr"][0]) / s, (ev.y - e["arr"][1]) / s)
        e["arr"] = (ev.x, ev.y)

    def ir(d):
        e["i"] = (e["i"] + d) % len(fotos)
        cargar()

    def guardar_actual(_=None):
        guardar(fotos[e["i"]], e["img"], e["caja"])
        if e["i"] == len(fotos) - 1:
            raiz.destroy()          # era la última: no hay nada más que hacer
        else:
            ir(1)

    paso = lambda: max(1, e["img"].width / 300)   # ajuste fino proporcional al tamaño de la foto
    for texto, orden in ((T["ant"], lambda: ir(-1)), (T["sig"], lambda: ir(1)),
                         (T["menos"], lambda: escalar(1 / 1.04)), (T["mas"], lambda: escalar(1.04)),
                         (T["auto"], cargar)):
        tk.Button(botones, text=texto, command=orden).pack(side="left", padx=4)
    tk.Button(botones, text="💾 " + T["guardar"], bg="#c8e6c9",
              command=guardar_actual).pack(side="left", padx=4)

    lienzo.bind("<ButtonPress-1>", lambda ev: e.update(arr=(ev.x, ev.y)))
    lienzo.bind("<B1-Motion>", arrastrar)
    lienzo.bind("<ButtonRelease-1>", lambda ev: e.update(arr=None))
    lienzo.bind("<MouseWheel>", lambda ev: escalar(1.04 if ev.delta > 0 else 1 / 1.04))
    lienzo.bind("<Button-4>", lambda ev: escalar(1.04))
    lienzo.bind("<Button-5>", lambda ev: escalar(1 / 1.04))
    raiz.bind("<Return>", guardar_actual)
    raiz.bind("<KP_Enter>", guardar_actual)
    raiz.bind("<Escape>", lambda ev: raiz.destroy())
    raiz.bind("<Next>", lambda ev: ir(1))
    raiz.bind("<Prior>", lambda ev: ir(-1))
    raiz.bind("<Left>", lambda ev: mover(-paso(), 0))
    raiz.bind("<Right>", lambda ev: mover(paso(), 0))
    raiz.bind("<Up>", lambda ev: mover(0, -paso()))
    raiz.bind("<Down>", lambda ev: mover(0, paso()))
    for k in ("<plus>", "<KP_Add>"):
        raiz.bind(k, lambda ev: escalar(1.04))
    for k in ("<minus>", "<KP_Subtract>"):
        raiz.bind(k, lambda ev: escalar(1 / 1.04))

    cargar()
    raiz.mainloop()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "auto":
        modo_auto(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) >= 2 and sys.argv[1] == "manual":
        modo_manual(sys.argv[2:])
    elif len(sys.argv) >= 2 and sys.argv[1] == "contar":
        print(len(listar(sys.argv[2:])))
    else:
        sys.exit(__doc__)
