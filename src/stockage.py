"""Accès à MinIO (originaux : pages et figures) et à PostgreSQL (métadonnées).

Les réglages viennent du fichier .env (jamais de mot de passe dans le code).
Le stockage MinIO n'est utilisé par l'API que si  STOCKAGE=minio  dans .env ;
sinon (ou si MinIO est injoignable) les fichiers sont lus sur le disque (data/ingestion/).
"""
from __future__ import annotations

import logging
import os

from src.config import RACINE  # noqa: F401  (charge le fichier .env)

journal = logging.getLogger("maintidoc.stockage")


def nom_bucket() -> str:
    return os.getenv("MINIO_BUCKET", "maintidoc")


def client_minio():
    from minio import Minio

    return Minio(
        os.getenv("MINIO_ENDPOINT", "localhost:9000"),
        access_key=os.environ["MINIO_ROOT_USER"],
        secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        secure=False,
    )


def connexion_pg():
    import psycopg

    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "maintidoc"),
        user=os.getenv("POSTGRES_USER", "maintidoc"),
        password=os.environ["POSTGRES_PASSWORD"],
    )


def lire_original(chemin_relatif: str) -> bytes | None:
    """Renvoie le contenu d'un original depuis MinIO, ou None (l'appelant lit alors le disque)."""
    if os.getenv("STOCKAGE", "disque").lower() != "minio":
        return None
    try:
        reponse = client_minio().get_object(nom_bucket(), chemin_relatif.replace("\\", "/"))
        try:
            return reponse.read()
        finally:
            reponse.close()
            reponse.release_conn()
    except Exception as erreur:  # MinIO arrêté, objet absent, mauvais mot de passe...
        journal.warning("MinIO indisponible pour %s (%s) : lecture sur disque", chemin_relatif, erreur)
        return None
