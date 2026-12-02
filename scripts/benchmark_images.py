"""Benchmark des encodeurs texte-image (A et B) : une question en français retrouve-t-elle la bonne image ?

Même corpus d'images, mêmes requêtes (eval/benchmark_images_requetes.csv), même machine.
Chaque encodeur tourne dans un PROCESSUS SÉPARÉ (mémoire mesurée proprement).
Une requête compte comme réussie si l'une des images « attendues » est retrouvée : plusieurs
figures du corpus sont identiques (même panneau S-TEST ou T-TEST), toutes sont donc acceptées.

Lancer :  python scripts/benchmark_images.py
Écrit   :  eval/benchmark_outils.csv (lignes « Encodeur texte-image »), eval/images_resultats_detail.csv
"""
import argparse
import csv
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import RACINE  # noqa: E402

DONNEES = RACINE / "data" / "ingestion"
REQUETES = RACINE / "eval" / "benchmark_images_requetes.csv"
CSV_BENCH = RACINE / "eval" / "benchmark_outils.csv"
CSV_DETAIL = RACINE / "eval" / "images_resultats_detail.csv"
ENTETE = ["composant", "option", "qualite", "temps", "memoire", "licence", "decision"]
COMPOSANT = "Encodeur texte-image"


def charger_images():
    with open(DONNEES / "elements.jsonl", encoding="utf-8") as f:
        els = [json.loads(l) for l in f]
    return [(e["element_id"], DONNEES / e["chemin_image"]) for e in els if e["indexer_image"]]


def worker(cle: str, sortie: Path):
    import psutil

    from src.indexation.encodeurs import charger_encodeur_image

    images = charger_images()
    requetes = pd.read_csv(REQUETES, dtype=str)["requete"].tolist()
    t0 = time.perf_counter()
    enc = charger_encodeur_image(cle)
    t_charg = time.perf_counter() - t0
    t1 = time.perf_counter()
    v_img = enc.encoder_images([c for _, c in images])
    t_img = time.perf_counter() - t1
    t2 = time.perf_counter()
    v_txt = enc.encoder_textes(requetes)
    t_txt = time.perf_counter() - t2
    scores = v_txt @ v_img.T  # vecteurs normalisés : produit scalaire = cosinus

    info = psutil.Process().memory_info()
    pic = getattr(info, "peak_wset", None) or info.rss
    sortie.write_text(json.dumps({
        "nom": enc.nom, "licence": enc.licence, "chargement_s": t_charg,
        "images_s": t_img, "requetes_s": t_txt, "memoire_mo": pic / 1e6,
        "ids": [i for i, _ in images], "scores": scores.tolist(),
    }), encoding="utf-8")


def evaluer(res, attendus):
    ids = res["ids"]
    scores = np.array(res["scores"])
    r1 = r3 = 0
    rr = []
    detail = []
    for q, att in enumerate(attendus):
        ordre = [ids[i] for i in np.argsort(-scores[q])]
        rang = next((k + 1 for k, i in enumerate(ordre) if i in att), None)
        r1 += rang == 1
        r3 += rang is not None and rang <= 3
        rr.append(1 / rang if rang else 0)
        detail.append((rang, ordre[:3]))
    n = len(attendus)
    return r1 / n, r3 / n, sum(rr) / n, detail


def lancer():
    if not (DONNEES / "elements.jsonl").exists():
        sys.exit("Lancez d'abord :  python scripts/ingest.py --corpus corpus")
    req = pd.read_csv(REQUETES, dtype=str)
    attendus = [set(a.split(";")) for a in req["attendus"]]
    mesures, detail_all = {}, []
    for cle in ["A", "B"]:
        print(f"== encodeur {cle} (le premier lancement télécharge le modèle) ...")
        with tempfile.TemporaryDirectory() as tmp:
            sortie = Path(tmp) / "r.json"
            r = subprocess.run([sys.executable, __file__, "--worker", cle, "--json", str(sortie)])
            if r.returncode != 0:
                print(f"[!] encodeur {cle} a échoué (erreur ci-dessus) : ignoré.")
                continue
            res = json.loads(sortie.read_text(encoding="utf-8"))
        r1, r3, mrr, detail = evaluer(res, attendus)
        mesures[cle] = dict(res, r1=r1, r3=r3, mrr=mrr)
        for q, (rang, top3) in zip(req["requete"], detail):
            detail_all.append({"encodeur": cle, "requete": q, "rang_premier_bon": rang or "",
                               "top3": " | ".join(top3)})
    if not mesures:
        sys.exit("Aucun encodeur mesuré.")
    pd.DataFrame(detail_all).to_csv(CSV_DETAIL, index=False, encoding="utf-8")

    gagnant = max(mesures, key=lambda c: (mesures[c]["r3"], mesures[c]["mrr"]))
    n = len(req)
    lignes = []
    for cle, m in mesures.items():
        lignes.append({
            "composant": COMPOSANT, "option": f"{cle} : {m['nom']}",
            "qualite": f"Recall@1 {m['r1']:.0%}, Recall@3 {m['r3']:.0%}, MRR {m['mrr']:.2f} ({n} requêtes)",
            "temps": f"{m['chargement_s'] + m['images_s'] + m['requetes_s']:.0f} s "
                     f"(chargement {m['chargement_s']:.0f} s, images {m['images_s']:.0f} s)",
            "memoire": f"{m['memoire_mo']:.0f} Mo (pic)", "licence": m["licence"],
            "decision": "Retenu" if cle == gagnant else "Écarté",
        })
    ancien = []
    if CSV_BENCH.exists():
        with open(CSV_BENCH, encoding="utf-8", newline="") as f:
            ancien = [r for r in csv.DictReader(f) if r.get("composant") != COMPOSANT]
    with open(CSV_BENCH, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ENTETE)
        w.writeheader()
        w.writerows(ancien + lignes)
    print("\n" + pd.DataFrame(lignes).to_string(index=False))
    print(f"\nEncodeur retenu : {gagnant}  ->  mettez ENCODEUR_IMAGE={gagnant} dans votre .env")
    print("N'oubliez pas de vérifier la LICENCE de chaque modèle sur sa fiche Hugging Face.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--worker")
    p.add_argument("--json")
    a = p.parse_args()
    worker(a.worker, Path(a.json)) if a.worker else lancer()
