"""Création des collections Qdrant et insertion des éléments (texte et images).

Chaque élément garde toutes ses métadonnées en charge utile (payload) ; le champ
`groupes_acces` est indexé pour que le filtrage par groupe se fasse DANS la requête
Qdrant (livrable 2, partie 2.4).
"""
from __future__ import annotations

import uuid

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, PointStruct, VectorParams

CHAMPS_INDEXES = ["groupes_acces", "document_id", "famille", "equipement_id", "type_element"]


def id_point(element_id: str) -> str:
    """Identifiant Qdrant déterministe : un même élément garde le même id à chaque ingestion."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"maintidoc/{element_id}"))


def creer_collection(client: QdrantClient, nom: str, dimension: int):
    if client.collection_exists(nom):
        client.delete_collection(nom)
    client.create_collection(nom, vectors_config=VectorParams(size=dimension, distance=Distance.COSINE))
    for champ in CHAMPS_INDEXES:
        client.create_payload_index(nom, field_name=champ, field_schema=PayloadSchemaType.KEYWORD)


def inserer(client: QdrantClient, nom: str, elements: list[dict], vecteurs: np.ndarray, lot: int = 64):
    assert len(elements) == len(vecteurs), "autant de vecteurs que d'éléments"
    points = [
        PointStruct(id=id_point(e["element_id"]), vector=v.tolist(), payload=e)
        for e, v in zip(elements, vecteurs)
    ]
    for i in range(0, len(points), lot):
        client.upsert(nom, points=points[i : i + lot])
