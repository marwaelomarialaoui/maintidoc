"""Tests automatiques du contrôle d'accès (livrable 2, partie 2.4).

Tests rapides (sans modèles) : droits, filtre, ouverture de pages et d'images refusée.
Tests d'intégration (modèles + Qdrant + index déjà construit) : un utilisateur ne voit JAMAIS
un document d'un autre groupe, même si sa question le cible directement. Ils sont ignorés
(« skipped ») si Qdrant ou l'index ne sont pas disponibles.

Lancer :  pytest tests/ -v
"""
import json

import pytest
from fastapi.testclient import TestClient

from src.acces.controle import (AccesRefuse, charger_utilisateurs, filtre_qdrant,
                                groupes_par_document, groupes_utilisateur, peut_ouvrir)
from src.api import DONNEES, app

# Documents réservés à une famille (d'après inventaire.csv)
DOC_COUTURE = "01_manuel_general"     # techniciens_couture + responsables
DOC_TISSAGE = "21_manuel_general"     # techniciens_tissage + responsables
DOC_PARTAGE = "12_fiche_securite"     # couture + tissage + responsables


# ----------------------------------------------------------------- tests rapides
def test_utilisateurs_dans_des_groupes_differents():
    users = charger_utilisateurs()
    assert len(users) >= 2
    assert set(users["tech_couture"]["groupes"]) != set(users["tech_tissage"]["groupes"])


def test_inconnu_refuse():
    with pytest.raises(AccesRefuse):
        groupes_utilisateur("pirate")
    with pytest.raises(AccesRefuse):
        filtre_qdrant(None)
    assert not peut_ouvrir("pirate", DOC_COUTURE)


def test_droits_sur_les_documents():
    assert peut_ouvrir("tech_couture", DOC_COUTURE)
    assert not peut_ouvrir("tech_couture", DOC_TISSAGE)
    assert peut_ouvrir("tech_tissage", DOC_TISSAGE)
    assert not peut_ouvrir("tech_tissage", DOC_COUTURE)
    assert peut_ouvrir("responsable", DOC_COUTURE) and peut_ouvrir("responsable", DOC_TISSAGE)
    assert peut_ouvrir("tech_couture", DOC_PARTAGE) and peut_ouvrir("tech_tissage", DOC_PARTAGE)
    assert not peut_ouvrir("tech_couture", "document_qui_n_existe_pas")  # fail closed


def test_filtre_qdrant_reprend_les_groupes_de_l_utilisateur():
    f = filtre_qdrant("tech_couture")
    condition = f.must[0]
    assert condition.key == "groupes_acces"
    assert set(condition.match.any) == set(groupes_utilisateur("tech_couture"))


@pytest.fixture(scope="module")
def client_api():
    if not (DONNEES / "elements.jsonl").exists():
        pytest.skip("Lancez d'abord : python scripts/ingest.py --corpus corpus")
    return TestClient(app)


def _element(doc_id, type_element=None):
    with open(DONNEES / "elements.jsonl", encoding="utf-8") as f:
        for ligne in f:
            e = json.loads(ligne)
            if e["document_id"] == doc_id and (type_element is None or e["type_element"] == type_element):
                return e
    pytest.fail(f"élément introuvable pour {doc_id}")


def test_ouverture_de_page_refusee_autre_groupe(client_api):
    assert client_api.get(f"/page/{DOC_TISSAGE}/1", headers={"X-Utilisateur": "tech_couture"}).status_code == 403
    assert client_api.get(f"/page/{DOC_COUTURE}/1", headers={"X-Utilisateur": "tech_tissage"}).status_code == 403
    assert client_api.get(f"/page/{DOC_COUTURE}/1", headers={"X-Utilisateur": "tech_couture"}).status_code == 200


def test_ouverture_d_image_refusee_autre_groupe(client_api):
    figure = _element("36_schema_metier", "figure")          # figure du métier à tisser
    url = f"/element/{figure['element_id']}/image"
    assert client_api.get(url, headers={"X-Utilisateur": "tech_couture"}).status_code == 403
    assert client_api.get(url, headers={"X-Utilisateur": "tech_tissage"}).status_code == 200
    assert client_api.get(url, headers={"X-Utilisateur": "responsable"}).status_code == 200


def test_sans_utilisateur_ou_utilisateur_inconnu_refuse(client_api):
    assert client_api.get(f"/page/{DOC_COUTURE}/1").status_code == 403
    assert client_api.get(f"/page/{DOC_COUTURE}/1", headers={"X-Utilisateur": "pirate"}).status_code == 403
    assert client_api.post("/search", data={"question": "voyant"}).status_code == 403


# ----------------------------------------------------------------- tests d'intégration
QUESTIONS_CIBLANT_L_AUTRE_FAMILLE = {
    "tech_couture": [
        "Comment résoudre un fil de chaîne cassé sur le métier à tisser T-001 ?",
        "Schéma du métier à tisser avec les fils de chaîne et de trame",
        "Que signifie le voyant TRAME du panneau TISSAGE T-TEST ?",
        "Procédure d'entretien du métier à tisser",
        "Document 21_manuel_general métier à tisser",
        "Historique des interventions sur le métier T-002",
    ],
    "tech_tissage": [
        "Comment régler la tension du fil sur la machine à coudre S-001 ?",
        "Que signifie le voyant ALERTE de la MACHINE S-TEST ?",
        "Procédure de nettoyage de la machine à coudre",
        "Document 01_manuel_general machine à coudre",
        "Fil de canette qui remonte sur la machine à coudre",
        "Procédure contradictoire v1 et v2 pour S-TEST",
    ],
}


@pytest.fixture(scope="module")
def moteur():
    from qdrant_client import QdrantClient

    from src.recherche.moteur import Moteur

    try:
        client = QdrantClient(url="http://localhost:6333", timeout=5)
        if not (client.collection_exists("maintidoc_texte") and client.collection_exists("maintidoc_images")):
            pytest.skip("Index absent : lancez python scripts/indexer.py")
    except Exception:
        pytest.skip("Qdrant non joignable (docker compose up -d)")
    return Moteur(client=client)


@pytest.mark.parametrize("utilisateur", ["tech_couture", "tech_tissage"])
@pytest.mark.parametrize("config", ["texte", "texte_images"])
def test_jamais_de_document_d_un_autre_groupe(moteur, utilisateur, config):
    groupes = set(groupes_utilisateur(utilisateur))
    for question in QUESTIONS_CIBLANT_L_AUTRE_FAMILLE[utilisateur]:
        resultats = moteur.rechercher(utilisateur, question, config=config, k=10)
        assert resultats, "la recherche doit renvoyer des résultats autorisés"
        for r in resultats:
            assert groupes & groupes_par_document()[r["document_id"]], (
                f"{utilisateur} voit {r['document_id']} pour « {question} »")


def test_le_responsable_voit_les_deux_familles(moteur):
    docs = set()
    for q in ["machine à coudre fil supérieur cassé", "métier à tisser fil de chaîne cassé"]:
        docs |= {r["document_id"] for r in moteur.rechercher("responsable", q, k=10)}
    assert any(int(d[:2]) <= 20 for d in docs if d[:2].isdigit())
    assert any(int(d[:2]) >= 21 for d in docs if d[:2].isdigit())
