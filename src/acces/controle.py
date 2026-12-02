"""Contrôle d'accès : qui a le droit de voir quoi.

Source de vérité : corpus/inventaire.csv (colonne groupe_acces) et config/utilisateurs.yaml.
Principe « fail closed » : utilisateur inconnu, document inconnu ou groupe absent => REFUS.
"""
from __future__ import annotations

import csv
import logging
from functools import lru_cache

import yaml
from qdrant_client.models import FieldCondition, Filter, MatchAny

from src.config import RACINE

journal = logging.getLogger("maintidoc.acces")


class AccesRefuse(Exception):
    """Levée quand un utilisateur n'a pas le droit d'accéder à une ressource."""


@lru_cache(maxsize=1)
def charger_utilisateurs() -> dict:
    with open(RACINE / "config" / "utilisateurs.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["utilisateurs"]


@lru_cache(maxsize=1)
def groupes_par_document() -> dict[str, frozenset]:
    """document_id -> groupes autorisés, lus dans l'inventaire."""
    resultat = {}
    with open(RACINE / "corpus" / "inventaire.csv", encoding="utf-8-sig", newline="") as f:
        for ligne in csv.DictReader(f):
            groupes = {g.strip() for g in ligne["groupe_acces"].split(";") if g.strip()}
            resultat[ligne["document_id"].strip()] = frozenset(groupes)
    return resultat


def groupes_utilisateur(utilisateur: str | None) -> list[str]:
    users = charger_utilisateurs()
    if not utilisateur or utilisateur not in users:
        journal.warning("acces refuse : utilisateur inconnu (%r)", utilisateur)
        raise AccesRefuse("utilisateur inconnu")
    return list(users[utilisateur]["groupes"])


def peut_ouvrir(utilisateur: str | None, document_id: str) -> bool:
    try:
        groupes = set(groupes_utilisateur(utilisateur))
    except AccesRefuse:
        return False
    autorises = groupes_par_document().get(document_id, frozenset())
    return bool(groupes & autorises)


def verifier_acces_document(utilisateur: str | None, document_id: str) -> None:
    if not peut_ouvrir(utilisateur, document_id):
        journal.warning("acces refuse : utilisateur=%s document=%s", utilisateur, document_id)
        raise AccesRefuse(f"accès refusé au document {document_id}")


def filtre_qdrant(utilisateur: str | None) -> Filter:
    """Filtre appliqué DANS la requête Qdrant, avant toute recherche."""
    groupes = groupes_utilisateur(utilisateur)
    return Filter(must=[FieldCondition(key="groupes_acces", match=MatchAny(any=groupes))])
