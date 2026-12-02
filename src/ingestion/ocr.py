"""Deux moteurs OCR locaux, utilisés par ingest.py et benchmark_ocr.py."""
from pathlib import Path

from src import config

_easyocr_reader = None


def ocr_tesseract(image_path: str) -> str:
    import pytesseract
    from PIL import Image

    cmd = config.TESSERACT_CMD
    if cmd and Path(cmd).exists():
        pytesseract.pytesseract.tesseract_cmd = cmd
    with Image.open(image_path) as img:
        return pytesseract.image_to_string(img, lang=config.OCR_LANGUES_TESSERACT)


def charger_easyocr():
    """Charge le modèle EasyOCR une seule fois (téléchargement au premier appel)."""
    global _easyocr_reader
    if _easyocr_reader is None:
        import easyocr

        _easyocr_reader = easyocr.Reader(config.OCR_LANGUES_EASYOCR, gpu=False, verbose=False)
    return _easyocr_reader


def ocr_easyocr(image_path: str) -> str:
    lecteur = charger_easyocr()
    # paragraph=True regroupe les lignes proches en paragraphes
    lignes = lecteur.readtext(str(image_path), detail=0, paragraph=True)
    return "\n\n".join(lignes)


MOTEURS = {"tesseract": ocr_tesseract, "easyocr": ocr_easyocr}
