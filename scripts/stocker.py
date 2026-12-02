"""Range les originaux dans MinIO et les métadonnées dans PostgreSQL.

À lancer après  scripts/ingest.py , quand  docker compose up -d  tourne :
    python scripts/stocker.py
Le script est relançable sans danger (les objets et lignes existants sont remplacés).
"""
from __future__ import annotations

import json
import mimetypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import RACINE  # noqa: E402
from src.stockage import client_minio, connexion_pg, nom_bucket  # noqa: E402

DONNEES = RACINE / "data" / "ingestion"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id    text PRIMARY KEY,
    titre          text,
    version        text,
    famille        text,
    type_document  text,
    equipement_id  text[],
    groupes_acces  text[]
);
CREATE TABLE IF NOT EXISTS elements (
    element_id     text PRIMARY KEY,
    document_id    text REFERENCES documents(document_id),
    page           integer,
    type_element   text,
    section        text,
    texte          text,
    chemin_page    text,
    chemin_image   text,
    groupes_acces  text[]
);
"""


def lire_elements() -> list[dict]:
    chemin = DONNEES / "elements.jsonl"
    if not chemin.exists():
        sys.exit("Lancez d'abord :  python scripts/ingest.py --corpus corpus --ocr tesseract")
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f if ligne.strip()]


def vers_minio(elements: list[dict]) -> int:
    client = client_minio()
    nom = nom_bucket()
    if not client.bucket_exists(nom):
        client.make_bucket(nom)
    chemins = {e[cle] for e in elements for cle in ("chemin_page", "chemin_image") if e.get(cle)}
    envoyes = 0
    for rel in sorted(chemins):
        fichier = DONNEES / rel
        if not fichier.exists():
            print(f"  absent sur disque : {rel}")
            continue
        type_mime = mimetypes.guess_type(fichier.name)[0] or "application/octet-stream"
        client.fput_object(nom, rel.replace("\\", "/"), str(fichier), content_type=type_mime)
        envoyes += 1
    return envoyes


def vers_postgres(elements: list[dict]) -> tuple[int, int]:
    documents = {}
    for e in elements:
        documents.setdefault(e["document_id"], e)
    with connexion_pg() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA)
            for d in documents.values():
                cur.execute(
                    """INSERT INTO documents (document_id, titre, version, famille, type_document,
                                              equipement_id, groupes_acces)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (document_id) DO UPDATE SET
                         titre = EXCLUDED.titre, version = EXCLUDED.version, famille = EXCLUDED.famille,
                         type_document = EXCLUDED.type_document, equipement_id = EXCLUDED.equipement_id,
                         groupes_acces = EXCLUDED.groupes_acces""",
                    (d["document_id"], d.get("titre_document"), d.get("version"), d.get("famille"),
                     d.get("type_document"), d.get("equipement_id") or [], d.get("groupes_acces") or []),
                )
            for e in elements:
                cur.execute(
                    """INSERT INTO elements (element_id, document_id, page, type_element, section, texte,
                                             chemin_page, chemin_image, groupes_acces)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (element_id) DO UPDATE SET
                         document_id = EXCLUDED.document_id, page = EXCLUDED.page,
                         type_element = EXCLUDED.type_element, section = EXCLUDED.section,
                         texte = EXCLUDED.texte, chemin_page = EXCLUDED.chemin_page,
                         chemin_image = EXCLUDED.chemin_image, groupes_acces = EXCLUDED.groupes_acces""",
                    (e["element_id"], e["document_id"], e.get("page"), e.get("type_element"),
                     e.get("section"), e.get("texte"), e.get("chemin_page"), e.get("chemin_image"),
                     e.get("groupes_acces") or []),
                )
            cur.execute("SELECT count(*) FROM documents")
            nb_documents = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM elements")
            nb_elements = cur.fetchone()[0]
    return nb_documents, nb_elements


def main() -> None:
    elements = lire_elements()
    print(f"{len(elements)} éléments lus dans {DONNEES / 'elements.jsonl'}")
    print("MinIO : envoi des pages et figures ...")
    print(f"  {vers_minio(elements)} fichiers dans le bucket « {nom_bucket()} »")
    print("PostgreSQL : écriture des métadonnées ...")
    nb_documents, nb_elements = vers_postgres(elements)
    print(f"  tables documents : {nb_documents} lignes ; elements : {nb_elements} lignes")
    print("Terminé.")


if __name__ == "__main__":
    main()
