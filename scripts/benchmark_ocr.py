"""Benchmark OCR : Tesseract contre EasyOCR sur les pages scannées du corpus.

Chaque moteur tourne dans un PROCESSUS SÉPARÉ (mémoire mesurée proprement), sur les
mêmes pages et la même machine.

Étapes :
  1) python scripts/benchmark_ocr.py --preparer
       -> crée eval/ocr_pages/*.png (pages à lire) et eval/ocr_reference/*.txt (vides)
       Recopiez à la main le texte de chaque page dans le .txt correspondant : c'est la
       vérité terrain qui permet de calculer le taux d'erreur (CER / WER).
  2) python scripts/benchmark_ocr.py
       -> eval/ocr_resultats_detail.csv + lignes OCR dans eval/benchmark_outils.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import pymupdf  # noqa: E402

from src.config import RACINE  # noqa: E402

DOSSIER_PAGES = RACINE / "eval" / "ocr_pages"
DOSSIER_REF = RACINE / "eval" / "ocr_reference"
CSV_BENCH = RACINE / "eval" / "benchmark_outils.csv"
CSV_DETAIL = RACINE / "eval" / "ocr_resultats_detail.csv"
ENTETE_BENCH = ["composant", "option", "qualite", "temps", "memoire", "licence", "decision"]
MOTEURS = {
    "tesseract": {"nom": "Tesseract (pytesseract, fra)", "licence": "Apache 2.0"},
    "easyocr": {"nom": "EasyOCR 1.7.2 (fr)", "licence": "Apache 2.0"},
}
DPI = 200


# ------------------------------------------------------------------ préparation
def pages_scannees(corpus: Path) -> list[tuple[str, int, Path]]:
    inv = pd.read_csv(corpus / "inventaire.csv", dtype=str, keep_default_na=False)
    pages = []
    for _, l in inv[inv["format"] == "pdf_scanne"].iterrows():
        with pymupdf.open(corpus / l["fichier"]) as doc:
            for page in doc:
                pages.append((l["document_id"], page.number + 1, corpus / l["fichier"]))
    return pages


def preparer(corpus: Path):
    DOSSIER_PAGES.mkdir(parents=True, exist_ok=True)
    DOSSIER_REF.mkdir(parents=True, exist_ok=True)
    for doc_id, n, pdf in pages_scannees(corpus):
        with pymupdf.open(pdf) as doc:
            doc[n - 1].get_pixmap(dpi=DPI).save(DOSSIER_PAGES / f"{doc_id}_p{n}.png")
        ref = DOSSIER_REF / f"{doc_id}_p{n}.txt"
        if not ref.exists():
            ref.write_text("", encoding="utf-8")
    print(f"Images : {DOSSIER_PAGES}\nRéférences à remplir : {DOSSIER_REF}")
    print("Ouvrez chaque image, recopiez le texte de la page dans le .txt du même nom.")


# ------------------------------------------------------------------ mesures
def normaliser(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def distance(a, b) -> int:
    """Distance de Levenshtein (a et b : chaînes ou listes de mots)."""
    if len(a) < len(b):
        a, b = b, a
    prec = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cour = [i]
        for j, cb in enumerate(b, 1):
            cour.append(min(prec[j] + 1, cour[j - 1] + 1, prec[j - 1] + (ca != cb)))
        prec = cour
    return prec[-1]


def cer_wer(ref: str, hyp: str) -> tuple[float, float]:
    ref, hyp = normaliser(ref), normaliser(hyp)
    cer = distance(ref, hyp) / max(len(ref), 1)
    wer = distance(ref.split(), hyp.split()) / max(len(ref.split()), 1)
    return cer, wer


# ------------------------------------------------------------------ processus worker
def worker(moteur: str, sortie_json: Path):
    import psutil

    from src.ingestion import ocr

    images = sorted(DOSSIER_PAGES.glob("*.png"))
    proc = psutil.Process()
    t0 = time.perf_counter()
    if moteur == "easyocr":
        ocr.charger_easyocr()  # téléchargement/chargement du modèle compté à part
    t_init = time.perf_counter() - t0

    resultats = {}
    t1 = time.perf_counter()
    for img in images:
        d = time.perf_counter()
        texte = ocr.MOTEURS[moteur](str(img))
        resultats[img.stem] = {"texte": texte, "secondes": time.perf_counter() - d}
    t_infer = time.perf_counter() - t1

    info = proc.memory_info()
    pic = getattr(info, "peak_wset", None) or info.rss  # pic réel sous Windows, sinon RSS
    sortie_json.write_text(
        json.dumps(
            {"init_s": t_init, "inference_s": t_infer, "memoire_mo": pic / 1e6, "pages": resultats},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


# ------------------------------------------------------------------ orchestration
def lancer(moteurs: list[str]):
    if not list(DOSSIER_PAGES.glob("*.png")):
        sys.exit("Pas d'images : lancez d'abord  python scripts/benchmark_ocr.py --preparer")

    refs = {p.stem: normaliser(p.read_text(encoding="utf-8")) for p in DOSSIER_REF.glob("*.txt")}
    refs = {k: v for k, v in refs.items() if v}
    pages = [p.stem for p in sorted(DOSSIER_PAGES.glob("*.png"))]
    manquantes = [p for p in pages if p not in refs]
    if manquantes:
        print(f"[!] Références manquantes ({len(manquantes)}/{len(pages)}) : CER/WER incomplets.")
        print("    Remplissez eval/ocr_reference/*.txt pour une mesure de qualité fiable.\n")

    mesures, details = {}, []
    for m in moteurs:
        print(f"== {m} ...")
        with tempfile.TemporaryDirectory() as tmp:
            sortie = Path(tmp) / "res.json"
            r = subprocess.run([sys.executable, __file__, "--worker", m, "--json", str(sortie)])
            if r.returncode != 0:
                print(f"[!] {m} a échoué (voir l'erreur ci-dessus) : moteur ignoré.")
                continue
            res = json.loads(sortie.read_text(encoding="utf-8"))
        cers, wers = [], []
        for page, d in res["pages"].items():
            ligne = {"moteur": m, "page": page, "secondes": round(d["secondes"], 2),
                     "cer": "", "wer": "", "caracteres_lus": len(normaliser(d["texte"]))}
            if page in refs:
                cer, wer = cer_wer(refs[page], d["texte"])
                cers.append(cer)
                wers.append(wer)
                ligne["cer"], ligne["wer"] = round(cer, 4), round(wer, 4)
            details.append(ligne)
        mesures[m] = {
            "cer": sum(cers) / len(cers) if cers else None,
            "wer": sum(wers) / len(wers) if wers else None,
            "temps": res["init_s"] + res["inference_s"],
            "init": res["init_s"],
            "memoire": res["memoire_mo"],
            "textes": {p: d["texte"] for p, d in res["pages"].items()},
        }

    if not mesures:
        sys.exit("Aucun moteur n'a pu être mesuré.")

    # accord entre moteurs (utile si les références sont incomplètes)
    if len(mesures) == 2 and not refs:
        import difflib
        a, b = [m["textes"] for m in mesures.values()]
        acc = [difflib.SequenceMatcher(None, normaliser(a[p]), normaliser(b[p])).ratio() for p in a]
        print(f"Accord moyen entre les deux moteurs : {sum(acc) / len(acc):.1%} (≠ qualité réelle)")

    pd.DataFrame(details).to_csv(CSV_DETAIL, index=False, encoding="utf-8")

    # décision : plus petit CER si mesuré
    mesurables = {m: v for m, v in mesures.items() if v["cer"] is not None}
    gagnant = min(mesurables, key=lambda m: mesurables[m]["cer"]) if mesurables else None

    lignes = []
    for m, v in mesures.items():
        qualite = ("CER %.1f %% / WER %.1f %%" % (v["cer"] * 100, v["wer"] * 100)
                   if v["cer"] is not None else "non mesurée (références manquantes)")
        decision = "À décider" if gagnant is None else ("Retenu" if m == gagnant else "Écarté")
        lignes.append({
            "composant": "OCR", "option": MOTEURS[m]["nom"], "qualite": qualite,
            "temps": f"{v['temps']:.0f} s pour {len(pages)} pages (dont chargement {v['init']:.0f} s)",
            "memoire": f"{v['memoire']:.0f} Mo (pic)", "licence": MOTEURS[m]["licence"],
            "decision": decision,
        })

    ancien = []
    if CSV_BENCH.exists():
        with open(CSV_BENCH, encoding="utf-8", newline="") as f:
            ancien = [r for r in csv.DictReader(f) if r.get("composant") != "OCR"]
    with open(CSV_BENCH, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ENTETE_BENCH)
        w.writeheader()
        w.writerows(ancien + lignes)

    print("\n" + pd.DataFrame(lignes).to_string(index=False))
    print(f"\nÉcrit : {CSV_BENCH}\n        {CSV_DETAIL}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", default="corpus")
    p.add_argument("--preparer", action="store_true", help="crée les images et les fichiers de référence")
    p.add_argument("--moteurs", nargs="+", default=["tesseract", "easyocr"], choices=list(MOTEURS))
    p.add_argument("--worker", help=argparse.SUPPRESS)
    p.add_argument("--json", help=argparse.SUPPRESS)
    a = p.parse_args()

    if a.worker:
        worker(a.worker, Path(a.json))
    elif a.preparer:
        preparer(Path(a.corpus))
    else:
        lancer(a.moteurs)


if __name__ == "__main__":
    main()
