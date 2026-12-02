"""API FastAPI : recherche et ouverture contrôlée des pages et images.

Lancer :  uvicorn src.api:app --port 8000
L'utilisateur est transmis dans l'en-tête  X-Utilisateur  (utilisateurs FICTIFS, sans mot de passe :
une vraie authentification viendrait remplacer cet en-tête en production).
"""
from __future__ import annotations

import io
import json
import logging

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image

from src.acces.controle import AccesRefuse, groupes_utilisateur, verifier_acces_document
from src.config import RACINE
from src.recherche.moteur import CONFIGS, Moteur
from src.stockage import lire_original

DONNEES = RACINE / "data" / "ingestion"
TAILLE_MAX_PHOTO = 8 * 1024 * 1024
journal = logging.getLogger("maintidoc.api")

app = FastAPI(title="MaintiDoc – recherche multimodale (livrable 2)")
_moteur: Moteur | None = None
_index: dict | None = None


def get_moteur() -> Moteur:
    global _moteur
    if _moteur is None:
        _moteur = Moteur()
    return _moteur


def get_index() -> dict:
    """Index des éléments (id -> métadonnées). Les chemins de fichiers viennent d'ici,
    jamais de l'utilisateur : aucun risque de « path traversal »."""
    global _index
    if _index is None:
        _index = {"elements": {}, "pages": {}}
        with open(DONNEES / "elements.jsonl", encoding="utf-8") as f:
            for ligne in f:
                e = json.loads(ligne)
                _index["elements"][e["element_id"]] = e
                _index["pages"].setdefault((e["document_id"], e["page"]), e)
    return _index


def utilisateur_courant(x_utilisateur: str | None = Header(default=None)) -> str:
    try:
        groupes_utilisateur(x_utilisateur)
    except AccesRefuse:
        raise HTTPException(status_code=403, detail="Utilisateur inconnu ou non autorisé")
    return x_utilisateur


@app.get("/health")
def health():
    return {"statut": "ok"}


@app.post("/search")
async def search(
    question: str = Form(...),
    config: str = Form("texte_images"),
    k: int = Form(5),
    photo: UploadFile | None = File(default=None),
    utilisateur: str = Depends(utilisateur_courant),
    moteur: Moteur = Depends(get_moteur),
):
    question = question.strip()
    if not question or len(question) > 1000:
        raise HTTPException(400, "Question vide ou trop longue (1000 caractères maximum)")
    if config not in CONFIGS:
        raise HTTPException(400, f"config doit valoir l'une de {CONFIGS}")
    contenu = None
    if photo is not None and photo.filename:
        contenu = await photo.read()
        if len(contenu) > TAILLE_MAX_PHOTO:
            raise HTTPException(413, "Photo trop volumineuse (8 Mo maximum)")
        try:
            Image.open(io.BytesIO(contenu)).verify()
        except Exception:
            raise HTTPException(400, "Le fichier envoyé n'est pas une image valide")
    try:
        resultats = moteur.rechercher(utilisateur, question, contenu, config, max(1, min(k, 10)))
    except AccesRefuse:
        raise HTTPException(403, "Accès refusé")
    return {"utilisateur": utilisateur, "config": config, "photo": contenu is not None,
            "resultats": resultats}


def _servir(chemin_relatif: str):
    chemin = (DONNEES / chemin_relatif).resolve()
    if DONNEES.resolve() not in chemin.parents:
        raise HTTPException(404, "Fichier introuvable")
    contenu = lire_original(chemin_relatif)  # MinIO si STOCKAGE=minio, sinon None
    if contenu is not None:
        return Response(contenu, media_type="image/png")
    if not chemin.exists():
        raise HTTPException(404, "Fichier introuvable")
    return FileResponse(chemin)


@app.get("/element/{element_id}/image")
def image_element(element_id: str, utilisateur: str = Depends(utilisateur_courant)):
    e = get_index()["elements"].get(element_id)
    if e is None:
        raise HTTPException(404, "Élément introuvable")
    try:
        verifier_acces_document(utilisateur, e["document_id"])
    except AccesRefuse:
        raise HTTPException(403, "Accès refusé à cette image")
    return _servir(e.get("chemin_image") or e["chemin_page"])


@app.get("/page/{document_id}/{page}")
def page_document(document_id: str, page: int, utilisateur: str = Depends(utilisateur_courant)):
    try:
        verifier_acces_document(utilisateur, document_id)
    except AccesRefuse:
        raise HTTPException(403, "Accès refusé à ce document")
    e = get_index()["pages"].get((document_id, page))
    if e is None or not e.get("chemin_page"):
        raise HTTPException(404, "Page introuvable")
    return _servir(e["chemin_page"])
