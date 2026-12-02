"""Indexe les éléments de data/ingestion/elements.jsonl dans Qdrant (texte + images).

Exemple :  python scripts/indexer.py --encodeur-image A
Écrit aussi data/ingestion/indexation_rapport.json (modèles, durées) pour le README.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qdrant_client import QdrantClient  # noqa: E402

from src.config import RACINE  # noqa: E402
from src.indexation import qdrant_index as qi  # noqa: E402


def lire_elements(dossier: Path) -> list[dict]:
    with open(dossier / "elements.jsonl", encoding="utf-8") as f:
        return [json.loads(l) for l in f]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--donnees", default="data/ingestion")
    p.add_argument("--encodeur-image", default=os.getenv("ENCODEUR_IMAGE", "A"), choices=["A", "B"])
    p.add_argument("--qdrant-url", default=os.getenv("QDRANT_URL", "http://localhost:6333"))
    p.add_argument("--sans-texte", action="store_true")
    p.add_argument("--sans-images", action="store_true")
    a = p.parse_args()

    dossier = (RACINE / a.donnees) if not Path(a.donnees).is_absolute() else Path(a.donnees)
    elements = lire_elements(dossier)
    client = QdrantClient(url=a.qdrant_url)
    col_texte = os.getenv("COLLECTION_TEXTE", "maintidoc_texte")
    col_images = os.getenv("COLLECTION_IMAGES", "maintidoc_images")
    rapport = {"nb_elements": len(elements)}

    if not a.sans_texte:
        from src.indexation.encodeurs import EncodeurTexte

        t0 = time.perf_counter()
        enc = EncodeurTexte()
        rapport["texte_chargement_s"] = round(time.perf_counter() - t0, 1)
        t1 = time.perf_counter()
        vecs = enc.encoder([e["texte_indexe"] for e in elements])
        qi.creer_collection(client, col_texte, enc.dimension)
        qi.inserer(client, col_texte, elements, vecs)
        rapport["texte"] = {"modele": enc.nom, "dimension": enc.dimension, "points": len(elements),
                            "encodage_s": round(time.perf_counter() - t1, 1)}
        print(f"Index texte : {len(elements)} points ({rapport['texte']['encodage_s']} s)")

    if not a.sans_images:
        from src.indexation.encodeurs import charger_encodeur_image

        visuels = [e for e in elements if e["indexer_image"]]
        t0 = time.perf_counter()
        enc = charger_encodeur_image(a.encodeur_image)
        rapport["image_chargement_s"] = round(time.perf_counter() - t0, 1)
        t1 = time.perf_counter()
        vecs = enc.encoder_images([dossier / e["chemin_image"] for e in visuels])
        qi.creer_collection(client, col_images, enc.dimension)
        qi.inserer(client, col_images, visuels, vecs)
        rapport["images"] = {"encodeur": enc.cle, "modele": enc.nom, "dimension": enc.dimension,
                             "points": len(visuels), "encodage_s": round(time.perf_counter() - t1, 1)}
        print(f"Index images : {len(visuels)} points ({rapport['images']['encodage_s']} s)")

    (dossier / "indexation_rapport.json").write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Rapport :", dossier / "indexation_rapport.json")


if __name__ == "__main__":
    main()
