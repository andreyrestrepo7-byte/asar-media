#!/usr/bin/env python3
"""
ZapaBoom · ajuste de fotos de producto (solo luz y tamaño).

Uso:
    python3 herramientas/zapaboom_fotos.py <carpeta_fotos_originales> <carpeta_salida>

Qué hace con cada foto (en orden alfabético; la primera es la portada):
  1. Respeta la orientación EXIF y acepta JPG, PNG, WEBP y HEIC.
  2. Ajuste suave de luz: niveles automáticos sobre la luminancia (sin cambiar los
     colores del tenis), corrección de exposición si la foto está muy oscura o muy
     clara, y un enfoque leve. No quita fondos ni agrega nada.
  3. Tamaños:
       ig/NN.jpg   1080 x 1350 (4:5, feed de Instagram)
       cat/NN.jpg  1080 x 1080 (1:1, catálogo)
     Si la proporción de la foto es parecida al destino se recorta al centro; si es
     muy distinta se encaja completa con márgenes del color del borde de la foto,
     para no cortar el tenis.
  4. Escribe manifiesto.json con la lista de archivos y lo que se hizo.

Requiere Pillow (y pillow-heif para HEIC: pip install --break-system-packages pillow-heif).
"""
import json
import os
import statistics
import sys

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat

try:
    import pillow_heif  # noqa: F401
    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
TAMANOS = {"ig": (1080, 1350), "cat": (1080, 1080)}
TOLERANCIA_RECORTE = 0.12  # hasta 12 % de diferencia de proporción se recorta


def color_borde(img):
    """Mediana del color de los bordes (para rellenar márgenes sin que se note)."""
    w, h = img.size
    px = img.load()
    paso = max(1, min(w, h) // 60)
    muestras = []
    for x in range(0, w, paso):
        muestras += [px[x, 0], px[x, h - 1]]
    for y in range(0, h, paso):
        muestras += [px[0, y], px[w - 1, y]]
    return tuple(int(statistics.median(c[i] for c in muestras)) for i in range(3))


def ajustar_luz(img):
    notas = []
    # Niveles automáticos sobre la luminancia, aplicados igual a los 3 canales
    lum = img.convert("L")
    hist = lum.histogram()
    total = sum(hist)
    corte = total * 0.005
    acum, lo = 0, 0
    for i, v in enumerate(hist):
        acum += v
        if acum > corte:
            lo = i
            break
    acum, hi = 0, 255
    for i in range(255, -1, -1):
        acum += hist[i]
        if acum > corte:
            hi = i
            break
    # Estiramiento con topes (negro hasta 20, blanco desde 235) para que nunca
    # oscurezca fondos ni queme blancos: solo recupera el rango perdido.
    lo, hi = min(lo, 20), max(hi, 235)
    if lo > 2 or hi < 253:
        escala = 255.0 / (hi - lo)
        tabla = [max(0, min(255, int((i - lo) * escala))) for i in range(256)]
        img = img.point(tabla * 3)
        notas.append(f"niveles {lo}-{hi}")
    # Exposición: solo se aclaran fotos oscuras; los fondos blancos se respetan
    media = ImageStat.Stat(img.convert("L")).mean[0]
    if media < 100:
        f = min(1.3, 120 / max(media, 1))
        img = ImageEnhance.Brightness(img).enhance(f)
        notas.append(f"aclarada x{f:.2f}")
    # Contraste y enfoque leves
    img = ImageEnhance.Contrast(img).enhance(1.04)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=45, threshold=3))
    notas.append("contraste +4 %, enfoque leve")
    return img, notas


def a_tamano(img, destino):
    tw, th = destino
    w, h = img.size
    r_img, r_dst = w / h, tw / th
    if abs(r_img - r_dst) / r_dst <= TOLERANCIA_RECORTE:
        return ImageOps.fit(img, destino, Image.LANCZOS, centering=(0.5, 0.5)), "recorte al centro"
    lienzo = Image.new("RGB", destino, color_borde(img))
    copia = img.copy()
    copia.thumbnail(destino, Image.LANCZOS)
    lienzo.paste(copia, ((tw - copia.width) // 2, (th - copia.height) // 2))
    return lienzo, "encajada con márgenes"


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    origen, salida = sys.argv[1], sys.argv[2]
    archivos = sorted(f for f in os.listdir(origen) if os.path.splitext(f)[1].lower() in EXT)
    if not archivos:
        sys.exit(f"No hay fotos en {origen}")
    for k in TAMANOS:
        os.makedirs(os.path.join(salida, k), exist_ok=True)
    manifiesto = {"fotos": []}
    for n, nombre in enumerate(archivos[:10], 1):
        img = ImageOps.exif_transpose(Image.open(os.path.join(origen, nombre))).convert("RGB")
        if min(img.size) < 600:
            print(f"Aviso: {nombre} es pequeña ({img.size[0]}x{img.size[1]}); puede verse borrosa")
        img, notas = ajustar_luz(img)
        item = {"original": nombre, "ajustes": notas}
        for k, dst in TAMANOS.items():
            out, modo = a_tamano(img, dst)
            ruta = os.path.join(salida, k, f"{n:02d}.jpg")
            out.save(ruta, "JPEG", quality=90, optimize=True, progressive=True)
            item[k] = f"{k}/{n:02d}.jpg"
            item[f"{k}_modo"] = modo
        manifiesto["fotos"].append(item)
        print(f"{n:02d} {nombre}: {', '.join(notas)}")
    if len(archivos) > 10:
        print(f"Aviso: había {len(archivos)} fotos; se usaron las primeras 10")
    with open(os.path.join(salida, "manifiesto.json"), "w", encoding="utf-8") as f:
        json.dump(manifiesto, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
