"""Première évaluation de la recherche : texte seul  contre  texte + images (fusion RRF).

Lancer :  python scripts/evaluer_recherche.py
Lit     :  eval/questions_test.csv
Écrit   :  eval/resultats_evaluation.csv  (une ligne par question, 2 configurations)
           eval/metriques_recherche.csv   (Recall@5 et MRR@10, global et par type de question)
"""
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.acces.controle import peut_ouvrir  # noqa: E402
from src.config import RACINE  # noqa: E402

CONFIGS = {"texte": "texte seul", "texte_images": "texte + images (RRF)"}
RE_ATTENDU = re.compile(r"^\s*(\S+?)(?:\s+p\.?\s*(\d+))?\s*$")


def lire_questions(chemin: Path) -> list[dict]:
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def parser_attendus(texte: str):
    """« doc p.3;autre p.1 » -> [(doc, 3), (autre, 1)] ; « aucun (accès refusé) » -> None."""
    if texte.strip().lower().startswith("aucun"):
        return None
    attendus = []
    for morceau in texte.split(";"):
        m = RE_ATTENDU.match(morceau)
        if m:
            attendus.append((m.group(1), int(m.group(2)) if m.group(2) else None))
    return attendus


def rang_premier_bon(resultats: list[dict], attendus) -> int | None:
    for r in resultats:
        for doc, page in attendus:
            if r["document_id"] == doc and (page is None or r["page"] == page):
                return r["rang"]
    return None


def evaluer(moteur, questions: list[dict], racine: Path = RACINE) -> list[dict]:
    lignes = []
    for q in questions:
        photo = racine / q["photo"] if q["photo"].strip() else None
        attendus = parser_attendus(q["elements_attendus"])
        ligne = {"question_id": q["question_id"], "type_question": q["type_question"],
                 "utilisateur": q["utilisateur"], "avec_photo": photo is not None,
                 "elements_attendus": q["elements_attendus"]}
        for cle in CONFIGS:
            res = moteur.rechercher(q["utilisateur"], q["question"], photo=photo, config=cle, k=10)
            ligne[f"{cle}_top1"] = f"{res[0]['document_id']} p.{res[0]['page']}" if res else ""
            if attendus is None:  # question d'accès : on vérifie l'absence de fuite
                fuite = sum(not peut_ouvrir(q["utilisateur"], r["document_id"]) for r in res)
                ligne[f"{cle}_rang"] = ""
                ligne[f"{cle}_dans_top5"] = ""
                ligne[f"{cle}_fuites"] = fuite
            else:
                rang = rang_premier_bon(res, attendus)
                ligne[f"{cle}_rang"] = rang or ""
                ligne[f"{cle}_dans_top5"] = int(rang is not None and rang <= 5)
                ligne[f"{cle}_fuites"] = 0
        lignes.append(ligne)
    return lignes


def metriques(lignes: list[dict]) -> list[dict]:
    sorties = []
    groupes = [("TOUTES", lignes)] + [
        (t, [l for l in lignes if l["type_question"] == t]) for t in sorted({l["type_question"] for l in lignes})]
    for nom, sous in groupes:
        evaluables = [l for l in sous if l["texte_dans_top5"] != ""]
        if not evaluables:
            continue
        for cle, libelle in CONFIGS.items():
            n = len(evaluables)
            recall = sum(int(l[f"{cle}_dans_top5"]) for l in evaluables) / n
            mrr = sum((1 / int(l[f"{cle}_rang"])) if l[f"{cle}_rang"] != "" and int(l[f"{cle}_rang"]) <= 10 else 0
                      for l in evaluables) / n
            sorties.append({"groupe": nom, "configuration": libelle, "questions": n,
                            "Recall@5": round(recall, 3), "MRR@10": round(mrr, 3)})
    return sorties


def ecrire(chemin: Path, lignes: list[dict]):
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)


def main():
    from src.recherche.moteur import Moteur

    questions = lire_questions(RACINE / "eval" / "questions_test.csv")
    print(f"{len(questions)} questions ; chargement des modèles (peut prendre une minute)...")
    lignes = evaluer(Moteur(), questions)
    ecrire(RACINE / "eval" / "resultats_evaluation.csv", lignes)
    m = metriques(lignes)
    ecrire(RACINE / "eval" / "metriques_recherche.csv", m)

    print("\nRésultats par question (rang du premier bon résultat ; vide = absent du top 10) :")
    for l in lignes:
        print(f"  {l['question_id']} [{l['type_question']:<14}] texte: {str(l['texte_rang']):>2}   "
              f"texte+images: {str(l['texte_images_rang']):>2}   fuites: {l['texte_fuites'] + l['texte_images_fuites']}")
    print("\nMétriques :")
    for x in m:
        print(f"  {x['groupe']:<14} {x['configuration']:<22} n={x['questions']:<3} "
              f"Recall@5={x['Recall@5']:.2f}  MRR@10={x['MRR@10']:.2f}")
    fuites = sum(l["texte_fuites"] + l["texte_images_fuites"] for l in lignes)
    print(f"\nFuites entre groupes : {fuites} (doit être 0)")


if __name__ == "__main__":
    main()
