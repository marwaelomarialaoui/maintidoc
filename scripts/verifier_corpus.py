"""Vérifie que corpus/inventaire.csv est conforme aux consignes du livrable 1.
Usage : python scripts/verifier_corpus.py [dossier_corpus]
"""
import csv, os, re, sys
corpus = sys.argv[1] if len(sys.argv) > 1 else "corpus"
COLS = ("document_id,fichier,titre,famille_equipement,equipement_id,type_document,version,nb_pages,langue,format,"
        "elements_visuels,provenance,licence,genere_par_ia,outil_ia,verifie_par,corrections,groupe_acces,usage_test,remarques").split(",")
TYPES = {"manuel","procedure","fiche_securite","schema","codes_alarme","photo","historique"}
FORMATS = {"pdf_texte","pdf_scanne","image"}; USAGES = {"normal","contradictoire","injection","ambigu"}
err = []
with open(os.path.join(corpus, "inventaire.csv"), encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
if rows and list(rows[0].keys()) != COLS: err.append(f"colonnes inattendues : {list(rows[0].keys())}")
ids = [r["document_id"] for r in rows]
if len(ids) != len(set(ids)): err.append("document_id en double")
listed = set()
for r in rows:
    p = os.path.join(corpus, r["fichier"]); listed.add(os.path.normpath(p))
    if not os.path.exists(p): err.append(f"fichier absent : {r['fichier']}")
    elif os.path.splitext(os.path.basename(p))[0] != r["document_id"]: err.append(f"nom != document_id : {r['fichier']}")
    if not re.fullmatch(r"[a-z0-9_]+", r["document_id"]): err.append(f"id invalide : {r['document_id']}")
    if r["type_document"] not in TYPES: err.append(f"type invalide : {r['document_id']}")
    if r["format"] not in FORMATS: err.append(f"format invalide : {r['document_id']}")
    if r["usage_test"] not in USAGES: err.append(f"usage_test invalide : {r['document_id']}")
real = set()
for sub in ("documents", "images"):
    for root, _, fs in os.walk(os.path.join(corpus, sub)):
        for fn in fs:
            if fn != ".gitkeep": real.add(os.path.normpath(os.path.join(root, fn)))
for extra in sorted(real - listed): err.append(f"fichier non inventorié : {extra}")
n_scan = sum(r["format"] == "pdf_scanne" for r in rows); n_ctr = sum(r["usage_test"] == "contradictoire" for r in rows)
n_inj = sum(r["usage_test"] == "injection" for r in rows); n_vis = sum(r["elements_visuels"] != "aucun" for r in rows)
if not 30 <= len(rows) <= 50: err.append(f"{len(rows)} documents (30 à 50 attendus)")
if n_scan < 2: err.append("moins de 2 PDF scannés")
if n_ctr < 2: err.append("moins de 2 documents contradictoires")
if n_inj < 1: err.append("aucun document piégé")
if n_vis < 10: err.append("moins de 10 documents avec éléments visuels")
print(f"{len(rows)} lignes | scannés : {n_scan} | contradictoires : {n_ctr} | injection : {n_inj} | éléments visuels : {n_vis}")
if err:
    print("PROBLÈMES :"); [print(" -", e) for e in err]; sys.exit(1)
print("OK : le corpus est conforme.")
