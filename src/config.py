"""Configuration commune : chemins et variables d'environnement (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")

TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
OCR_LANGUES_TESSERACT = os.getenv("TESSERACT_LANG", "fra")
OCR_LANGUES_EASYOCR = ["fr"]
