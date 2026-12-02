"""Fabrique 6 « photos » de test (photos/q01.jpg ... q06.jpg) à partir des images du corpus.

Chaque photo est une VARIANTE (rotation, recadrage, luminosité, flou, compression JPEG) pour que
la recherche par photo ne soit pas un simple copier-coller de l'image indexée.
Ces photos sont synthétiques : à le préciser dans le rapport.
"""
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

RACINE = Path(__file__).resolve().parent.parent
SORTIE = RACINE / "photos"
IMAGES = RACINE / "corpus" / "images"

# (fichier de sortie, image source, rotation °, recadrage %, luminosité, flou)
VARIANTES = [
    ("q01.jpg", "photo_panneau_coudre.png", 4, 6, 0.80, 0.0),
    ("q02.jpg", "photo_panneau_coudre.png", -6, 10, 1.15, 1.2),
    ("q03.jpg", "photo_panneau_metier.png", 3, 8, 0.85, 0.0),
    ("q04.jpg", "photo_panneau_metier.png", -5, 5, 1.10, 1.0),
    ("q05.jpg", "schema_metier.png", 2, 7, 0.90, 0.8),
    ("q06.jpg", "photo_panneau_coudre.png", 8, 12, 0.75, 1.5),
]


def main():
    SORTIE.mkdir(exist_ok=True)
    for sortie, source, angle, recadrage, lumi, flou in VARIANTES:
        im = Image.open(IMAGES / source).convert("RGB")
        im = im.rotate(angle, expand=True, fillcolor=(235, 235, 235))
        w, h = im.size
        m = int(min(w, h) * recadrage / 100)
        im = im.crop((m, m, w - m, h - m))
        im = ImageEnhance.Brightness(im).enhance(lumi)
        if flou:
            im = im.filter(ImageFilter.GaussianBlur(flou))
        im.thumbnail((900, 900))
        im.save(SORTIE / sortie, "JPEG", quality=60)
        print("créé :", SORTIE / sortie)


if __name__ == "__main__":
    main()
