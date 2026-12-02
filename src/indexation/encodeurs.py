"""Encodeurs d'embeddings : texte (BGE-M3, imposé) et texte-image (2 candidats à comparer).

Encodeurs texte-image candidats (benchmark exigé, cf. scripts/benchmark_images.py) :
  A : CLIP multilingue de sentence-transformers
        images : clip-ViT-B-32  |  textes (français) : clip-ViT-B-32-multilingual-v1
  B : CLIP XLM-RoBERTa de LAION via open_clip
        xlm-roberta-base-ViT-B-32 (pretrained laion5b_s13b_b90k), texte ET images
Les licences sont à VÉRIFIER sur la fiche de chaque modèle (Hugging Face) et à
recopier dans le rapport.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image

MODELE_TEXTE = os.getenv("MODELE_TEXTE", "BAAI/bge-m3")


def _normaliser(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype="float32")
    return v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)


def _ouvrir(chemins) -> list[Image.Image]:
    images = []
    for c in chemins:
        with Image.open(c) as im:
            images.append(im.convert("RGB").copy())
    return images


# ------------------------------------------------------------------ texte (BGE-M3)
class EncodeurTexte:
    nom = MODELE_TEXTE

    def __init__(self):
        from sentence_transformers import SentenceTransformer

        self.modele = SentenceTransformer(self.nom)
        self.modele.max_seq_length = 512  # nos éléments font < 1 500 caractères
        self.dimension = self.modele.get_sentence_embedding_dimension()

    def encoder(self, textes: list[str], taille_lot: int = 16) -> np.ndarray:
        return self.modele.encode(
            textes, batch_size=taille_lot, normalize_embeddings=True, show_progress_bar=True
        )


# ------------------------------------------------------------------ texte-image A
class EncodeurClipSentenceTransformers:
    cle = "A"
    nom = "clip-ViT-B-32 + clip-ViT-B-32-multilingual-v1 (sentence-transformers)"
    licence = "à vérifier sur la fiche du modèle"

    def __init__(self):
        from sentence_transformers import SentenceTransformer

        self.modele_images = SentenceTransformer("clip-ViT-B-32")
        self.modele_textes = SentenceTransformer("sentence-transformers/clip-ViT-B-32-multilingual-v1")
        self.dimension = 512

    def encoder_images(self, chemins: list[str | Path]) -> np.ndarray:
        return _normaliser(self.modele_images.encode(_ouvrir(chemins), batch_size=8))

    def encoder_textes(self, textes: list[str]) -> np.ndarray:
        return _normaliser(self.modele_textes.encode(textes, batch_size=16))


# ------------------------------------------------------------------ texte-image B
class EncodeurOpenClipXlmr:
    cle = "B"
    nom = "xlm-roberta-base-ViT-B-32 / laion5b_s13b_b90k (open_clip)"
    licence = "à vérifier sur la fiche du modèle"
    _architecture = "xlm-roberta-base-ViT-B-32"
    _pretrained = "laion5b_s13b_b90k"

    def __init__(self):
        import open_clip
        import torch

        self.torch = torch
        self.modele, _, self.preprocess = open_clip.create_model_and_transforms(
            self._architecture, pretrained=self._pretrained
        )
        self.tokenizer = open_clip.get_tokenizer(self._architecture)
        self.modele.eval()
        self.dimension = 512

    def encoder_images(self, chemins) -> np.ndarray:
        sorties = []
        with self.torch.no_grad():
            for im in _ouvrir(chemins):
                x = self.preprocess(im).unsqueeze(0)
                sorties.append(self.modele.encode_image(x).cpu().numpy()[0])
        return _normaliser(np.stack(sorties))

    def encoder_textes(self, textes: list[str]) -> np.ndarray:
        with self.torch.no_grad():
            v = self.modele.encode_text(self.tokenizer(textes)).cpu().numpy()
        return _normaliser(v)


ENCODEURS_IMAGE = {"A": EncodeurClipSentenceTransformers, "B": EncodeurOpenClipXlmr}


def charger_encodeur_image(cle: str):
    if cle not in ENCODEURS_IMAGE:
        raise SystemExit(f"Encodeur image inconnu : {cle!r} (choix : {list(ENCODEURS_IMAGE)})")
    return ENCODEURS_IMAGE[cle]()
