"""Affiche le top 5 de chaque configuration pour une ou plusieurs questions de eval/questions_test.csv.

Exemple :  python scripts/voir_question.py Q09 Q17 Q14
Sert à l'analyse des échecs du rapport (que contenait le top 5 à la place du bon document ?).
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import RACINE  # noqa: E402
from src.recherche.moteur import Moteur  # noqa: E402


def main(ids):
    with open(RACINE / "eval" / "questions_test.csv", encoding="utf-8-sig", newline="") as f:
        questions = {q["question_id"]: q for q in csv.DictReader(f)}
    moteur = Moteur()
    for qid in ids:
        q = questions[qid]
        photo = RACINE / q["photo"] if q["photo"].strip() else None
        print(f"\n=== {qid} ({q['utilisateur']}) : {q['question']}")
        print(f"    attendu : {q['elements_attendus']}")
        for config in ("texte", "texte_images"):
            print(f"  -- {config}")
            for r in moteur.rechercher(q["utilisateur"], q["question"], photo=photo, config=config, k=5):
                print(f"     {r['rang']}. {r['document_id']} p.{r['page']} [{r['type_element']}] "
                      f"{r['section']} | listes : {', '.join(r['listes'])}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["Q09"])