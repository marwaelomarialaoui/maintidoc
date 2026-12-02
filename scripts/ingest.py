"""Relance toute l'ingestion depuis le dossier du corpus.

Exemple :  python scripts/ingest.py --corpus corpus --ocr tesseract
Sortie  :  data/ingestion/elements.jsonl, data/ingestion/figures/, data/ingestion/pages/
"""
import argparse
import collections
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ingestion.pipeline import ingerer  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Ingestion du corpus MaintiDoc")
    p.add_argument("--corpus", default="corpus", help="dossier du corpus (contient inventaire.csv)")
    p.add_argument("--out", default="data/ingestion", help="dossier de sortie")
    p.add_argument("--ocr", default="tesseract", choices=["tesseract", "easyocr"],
                   help="moteur OCR des PDF scannés (celui retenu après benchmark)")
    a = p.parse_args()

    debut = time.perf_counter()
    elements = ingerer(Path(a.corpus), Path(a.out), a.ocr)
    duree = time.perf_counter() - debut

    types = collections.Counter(e["type_element"] for e in elements)
    docs = len({e["document_id"] for e in elements})
    print(f"\n{len(elements)} éléments, {docs} documents, en {duree:.1f} s")
    for t, n in sorted(types.items()):
        print(f"  {t:<14} {n}")
    print(f"Fichier : {Path(a.out) / 'elements.jsonl'}")


if __name__ == "__main__":
    main()
