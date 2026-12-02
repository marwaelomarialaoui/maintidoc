"""Recherche multimodale : texte + images + photo, fusion RRF, filtrage par groupe.

Deux configurations comparées dans l'évaluation :
  - "texte"        : recherche textuelle seule (BGE-M3)
  - "texte_images" : recherche textuelle + recherche visuelle (question -> image)
                     + recherche par photo si une photo est fournie, fusionnées par RRF
"""
from __future__ import annotations

import io
import logging
import os
from collections import defaultdict

from qdrant_client import QdrantClient

from src.acces.controle import filtre_qdrant, groupes_utilisateur

journal = logging.getLogger("maintidoc.recherche")
CONFIGS = ("texte", "texte_images")
K_RRF = 60  # constante classique de Reciprocal Rank Fusion


def fusion_rrf(listes: dict, k_rrf: int = K_RRF):
    """Fusionne plusieurs listes classées. Chaque liste : [(element_id, payload, score), ...]."""
    scores = defaultdict(float)
    payloads, provenance, cosinus = {}, defaultdict(list), defaultdict(float)
    for nom, liste in listes.items():
        for rang, (eid, payload, score) in enumerate(liste, start=1):
            scores[eid] += 1.0 / (k_rrf + rang)
            payloads.setdefault(eid, payload)
            provenance[eid].append(f"{nom}#{rang}")
            cosinus[eid] = max(cosinus[eid], score)
    ordre = sorted(scores, key=lambda e: scores[e], reverse=True)
    return [(e, payloads[e], scores[e], cosinus[e], provenance[e]) for e in ordre]


class Moteur:
    def __init__(self, client=None, enc_texte=None, enc_image=None):
        self.client = client or QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"))
        self.col_texte = os.getenv("COLLECTION_TEXTE", "maintidoc_texte")
        self.col_images = os.getenv("COLLECTION_IMAGES", "maintidoc_images")
        self._enc_texte, self._enc_image = enc_texte, enc_image

    # chargement paresseux : les modèles ne sont chargés qu'au premier usage
    @property
    def enc_texte(self):
        if self._enc_texte is None:
            from src.indexation.encodeurs import EncodeurTexte

            self._enc_texte = EncodeurTexte()
        return self._enc_texte

    @property
    def enc_image(self):
        if self._enc_image is None:
            from src.indexation.encodeurs import charger_encodeur_image

            self._enc_image = charger_encodeur_image(os.getenv("ENCODEUR_IMAGE", "B"))
        return self._enc_image

    def _interroger(self, collection, vecteur, filtre, limite):
        points = self.client.query_points(
            collection, query=[float(x) for x in vecteur], query_filter=filtre,
            limit=limite, with_payload=True,
        ).points
        return [(p.payload["element_id"], p.payload, p.score) for p in points]

    def rechercher(self, utilisateur: str, question: str, photo=None,
                   config: str = "texte_images", k: int = 5, k_candidats: int = 20) -> list[dict]:
        if config not in CONFIGS:
            raise ValueError(f"configuration inconnue : {config!r}")
        # 1) droits : le filtre est construit AVANT toute recherche (lève AccesRefuse si inconnu)
        filtre = filtre_qdrant(utilisateur)
        groupes = set(groupes_utilisateur(utilisateur))

        # 2) recherches sur le corpus autorisé uniquement
        listes = {"texte": self._interroger(
            self.col_texte, self.enc_texte.encoder([question])[0], filtre, k_candidats)}
        if config == "texte_images":
            v = self.enc_image.encoder_textes([question])[0]
            listes["image"] = self._interroger(self.col_images, v, filtre, k_candidats)
            if photo is not None:
                if isinstance(photo, (bytes, bytearray)):
                    photo = io.BytesIO(photo)
                v = self.enc_image.encoder_images([photo])[0]
                listes["photo"] = self._interroger(self.col_images, v, filtre, k_candidats)

        # 3) fusion RRF, puis 4) restitution des k meilleurs
        resultats = []
        for eid, p, rrf, cos, prov in fusion_rrf(listes):
            if not groupes & set(p.get("groupes_acces", [])):  # ceinture de sécurité
                journal.error("résultat hors droits écarté : %s", eid)
                continue
            resultats.append({
                "rang": len(resultats) + 1, "element_id": eid, "document_id": p["document_id"],
                "titre_document": p.get("titre_document", ""), "page": p["page"],
                "type_element": p["type_element"], "section": p.get("section", ""),
                "extrait": p["texte"][:220], "a_une_image": bool(p.get("chemin_image") or p.get("chemin_page")),
                "score_rrf": round(rrf, 5), "score_cosinus_max": round(cos, 4), "listes": prov,
            })
            if len(resultats) == k:
                break
        return resultats
