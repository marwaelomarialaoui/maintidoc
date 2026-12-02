"""Ingestion du corpus MaintiDoc : PDF texte, PDF scannés (OCR) et images.

Chaque document est transformé en « éléments » recherchables. Un élément est un
dictionnaire (une ligne de elements.jsonl) avec les métadonnées de inventaire.csv :

    element_id, document_id, version, page, type_element, equipement_id, famille,
    groupes_acces, titre_document, section, texte, texte_indexe,
    chemin_page, chemin_image, indexer_image

Choix de découpage (à justifier dans le rapport) :
  * les documents suivent un gabarit à 9 sections numérotées (« 1. Objet… ») et
    tiennent sur 2 pages : on découpe donc par SECTION, pas par taille fixe ;
  * une section de plus de MAX_CARACTERES (~300 tokens) est coupée par paragraphes ;
  * aucun chevauchement : chaque morceau est préfixé par « titre — section », ce
    qui garde le contexte ; une section qui continue sur la page suivante donne un
    élément séparé, rattaché à la même section ;
  * chaque tableau est un élément (en-tête répété si le tableau est coupé) ;
  * chaque figure est un élément : image + légende ;
  * le tableau « Métadonnée / Valeur » du début et le pied de page sont ignorés :
    présents dans tous les documents, ils rendraient les documents trop similaires.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pandas as pd
import pymupdf

from src.ingestion.ocr import MOTEURS

MAX_CARACTERES = 1200
DPI_PAGE = 110
DPI_OCR = 200

RE_TITRE_SECTION = re.compile(r"^\s*(\d{1,2})\.\s+(\S.*)$")
RE_PIED = re.compile(r"Page\s+\d+\s*/\s*\d+")
RE_FIGURE = re.compile(r"^\s*Figure\s+(\d+)", re.IGNORECASE)


# --------------------------------------------------------------------------- inventaire
def lire_inventaire(corpus: Path) -> pd.DataFrame:
    df = pd.read_csv(corpus / "inventaire.csv", dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df


def liste(valeur: str) -> list[str]:
    """« a ; b ; c » -> ['a', 'b', 'c']"""
    return [v.strip() for v in valeur.split(";") if v.strip()]


def metadonnees(ligne) -> dict:
    return {
        "document_id": ligne["document_id"],
        "version": ligne["version"],
        "equipement_id": liste(ligne["equipement_id"]),
        "famille": ligne["famille_equipement"],
        "type_document": ligne["type_document"],
        "groupes_acces": liste(ligne["groupe_acces"]),
        "titre_document": ligne["titre"],
        "usage_test": ligne["usage_test"],
    }


def nettoyer(texte: str) -> str:
    texte = texte.replace("•\n", "- ")
    texte = re.sub(r"\s*\n\s*", " ", texte)
    return re.sub(r"[ \t]+", " ", texte).strip()


# --------------------------------------------------------------------------- découpage
def regrouper(paragraphes: list[str], maximum: int = MAX_CARACTERES) -> list[str]:
    """Regroupe des paragraphes en morceaux de taille <= maximum (sans les couper)."""
    morceaux, courant = [], ""
    for p in paragraphes:
        if courant and len(courant) + len(p) + 1 > maximum:
            morceaux.append(courant)
            courant = p
        else:
            courant = f"{courant}\n{p}".strip()
    if courant:
        morceaux.append(courant)
    return morceaux


def est_titre_section(paragraphe: str, numero_courant: int):
    """Un titre de section est court, sans point final, et son numéro augmente.

    Ces règles évitent de prendre une liste numérotée (« 1. Identifier le produit. »)
    pour un titre.
    """
    m = RE_TITRE_SECTION.match(paragraphe)
    if not m or len(paragraphe) > 80 or paragraphe.rstrip().endswith((".", ";", ":")):
        return None
    if int(m.group(1)) <= numero_courant:
        return None
    return m.group(1), m.group(2).strip()


def decouper_sections(paragraphes: list[str], section_precedente=None):
    """Découpe une liste de paragraphes en sections numérotées.

    Retourne [(numero, titre, [paragraphes])]. Les paragraphes placés avant le
    premier titre de la page prolongent la section précédente (section_precedente).
    """
    sections = []
    courant = None
    numero = 0
    if section_precedente:
        courant = [section_precedente[0], section_precedente[1], []]
        sections.append(courant)
        numero = int(section_precedente[0])
    for p in paragraphes:
        titre = est_titre_section(p, numero)
        if titre:
            courant = [titre[0], titre[1], []]
            sections.append(courant)
            numero = int(titre[0])
        elif courant is None:
            courant = ["0", "Introduction", [p]]
            sections.append(courant)
        else:
            courant[2].append(p)
    return [tuple(s) for s in sections]


def texte_indexe(titre_doc: str, section: str, corps: str) -> str:
    return f"{titre_doc} — {section}\n{corps}".strip()


# --------------------------------------------------------------------------- éléments
def nouvel_element(meta, page, element_id, type_element, section, texte, **extra):
    e = dict(meta)
    e.update(
        {
            "element_id": element_id,
            "page": page,
            "type_element": type_element,
            "section": section,
            "texte": texte,
            "texte_indexe": texte_indexe(meta["titre_document"], section, texte),
            "chemin_page": None,
            "chemin_image": None,
            "indexer_image": False,
        }
    )
    e.update(extra)
    return e


def tableaux_page(page):
    """Retourne [(bbox, lignes)] pour les tableaux de la page, hors tableau de métadonnées."""
    resultat = []
    for t in page.find_tables().tables:
        lignes = t.extract()
        if lignes and lignes[0] and (lignes[0][0] or "").strip().lower().startswith("métadonn"):
            resultat.append((pymupdf.Rect(t.bbox), None))  # à ignorer, mais exclu du texte
        else:
            resultat.append((pymupdf.Rect(t.bbox), lignes))
    return resultat


def lignes_en_morceaux(lignes, maximum=MAX_CARACTERES * 2):
    """Coupe un tableau en groupes de lignes, en répétant la ligne d'en-tête."""
    def cellule(c):
        morceaux = [m.strip() for m in (c or "").split("\n") if m.strip()]
        texte = ""
        for m in morceaux:
            # identifiant ou date coupés en deux (« INT-T-00 / 1 », « 2026-10- / 03 ») : on recolle
            if texte and (texte.endswith("-") or (m.isdigit() and not texte.endswith(" "))):
                texte += m
            else:
                texte += (" " if texte else "") + m
        return texte

    def ligne_txt(l):
        return " | ".join(cellule(c) for c in l)

    entete, corps = ligne_txt(lignes[0]), [ligne_txt(l) for l in lignes[1:]]
    morceaux, courant = [], []
    for l in corps:
        if courant and len(entete) + sum(len(x) + 1 for x in courant) + len(l) > maximum:
            morceaux.append([entete] + courant)
            courant = []
        courant.append(l)
    morceaux.append([entete] + courant)
    return ["\n".join(m) for m in morceaux]


def extraire_pdf_texte(doc, meta, dossier_figures: Path, dossier_pages: Path, sortie: Path):
    elements = []
    doc_id = meta["document_id"]
    section_courante = None  # (numero, titre) à reporter d'une page à l'autre

    for page in doc:
        n = page.number + 1
        chemin_page = dossier_pages / f"{doc_id}_p{n}.png"
        page.get_pixmap(dpi=DPI_PAGE).save(chemin_page)
        rel_page = chemin_page.relative_to(sortie).as_posix()

        tableaux = tableaux_page(page)
        bbox_tableaux = [b for b, _ in tableaux]
        meta_bas = max([b.y1 for b, l in tableaux if l is None], default=0)

        # --- blocs de texte hors images, tableaux, pied de page, titre et légendes
        paragraphes, legendes = [], []
        for b in page.get_text("blocks", sort=True):
            x0, y0, x1, y1, txt, _, genre = b
            if genre != 0 or not txt.strip():
                continue
            r = pymupdf.Rect(x0, y0, x1, y1)
            if RE_PIED.search(txt) or any(r.intersects(bt) for bt in bbox_tableaux):
                continue
            if n == 1 and meta_bas and y1 <= meta_bas and y1 < tableaux[0][0].y0 + 1:
                continue  # titre placé au-dessus du tableau de métadonnées
            propre = nettoyer(txt)
            if RE_FIGURE.match(propre):
                legendes.append(propre)
            else:
                paragraphes.append(propre)

        # --- éléments texte par section
        for numero, titre_s, paras in decouper_sections(paragraphes, section_courante):
            section = f"{numero}. {titre_s}"
            section_courante = (numero, titre_s)  # même si vide : le corps suit à la page suivante
            for i, morceau in enumerate(regrouper(paras)):
                suffixe = "" if i == 0 else f"_{chr(97 + i)}"
                elements.append(
                    nouvel_element(
                        meta, n, f"{doc_id}_p{n}_s{numero}{suffixe}", "texte", section, morceau,
                        chemin_page=rel_page,
                    )
                )

        # --- tableaux
        for i, (bbox, lignes) in enumerate(t for t in tableaux if t[1] is not None):
            for j, morceau in enumerate(lignes_en_morceaux(lignes)):
                suffixe = "" if j == 0 else f"_{chr(97 + j)}"
                elements.append(
                    nouvel_element(
                        meta, n, f"{doc_id}_p{n}_tab{i + 1}{suffixe}", "tableau", f"Tableau {i + 1}",
                        morceau, chemin_page=rel_page,
                    )
                )

        # --- figures (images intégrées)
        for i, img in enumerate(page.get_images(full=True)):
            pix = pymupdf.Pixmap(doc, img[0])
            if pix.n - pix.alpha >= 4:  # CMYK -> RGB
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            chemin_fig = dossier_figures / f"{doc_id}_p{n}_fig{i + 1}.png"
            pix.save(chemin_fig)
            legende = legendes[i] if i < len(legendes) else f"Figure {i + 1}"
            elements.append(
                nouvel_element(
                    meta, n, f"{doc_id}_p{n}_fig{i + 1}", "figure", f"Figure {i + 1}", legende,
                    chemin_page=rel_page, chemin_image=chemin_fig.relative_to(sortie).as_posix(),
                    indexer_image=True,
                )
            )
    return elements


def paragraphes_ocr(brut: str) -> list[str]:
    """Texte OCR -> paragraphes. Un titre de section est toujours isolé dans son paragraphe."""
    paragraphes, courant, numero = [], [], 0

    def vider():
        if courant:
            paragraphes.append(nettoyer(" ".join(courant)))
            courant.clear()

    for ligne in brut.splitlines():
        ligne = ligne.strip()
        if not ligne:
            vider()
            continue
        if RE_PIED.search(ligne):
            continue
        titre = est_titre_section(ligne, numero)
        if titre:
            vider()
            paragraphes.append(nettoyer(ligne))
            numero = int(titre[0])
        else:
            courant.append(ligne)
    vider()
    return paragraphes


def extraire_pdf_scanne(doc, meta, dossier_pages: Path, sortie: Path, moteur_ocr: str):
    """PDF scanné : chaque page est rendue en image, passée à l'OCR, puis découpée par section."""
    elements = []
    doc_id = meta["document_id"]
    ocr = MOTEURS[moteur_ocr]
    section_courante = None

    for page in doc:
        n = page.number + 1
        chemin_page = dossier_pages / f"{doc_id}_p{n}.png"
        page.get_pixmap(dpi=DPI_OCR).save(chemin_page)
        rel_page = chemin_page.relative_to(sortie).as_posix()

        brut = ocr(str(chemin_page))
        paragraphes = paragraphes_ocr(brut)

        # Élément visuel : la page scannée entière (retrouvable par l'index d'images)
        elements.append(
            nouvel_element(
                meta, n, f"{doc_id}_p{n}_page", "page_scannee", f"Page {n} (scan)",
                f"Page {n} scannée du document « {meta['titre_document']} »",
                chemin_page=rel_page, chemin_image=rel_page, indexer_image=True,
            )
        )
        # Éléments texte issus de l'OCR
        for numero, titre_s, paras in decouper_sections(paragraphes, section_courante):
            section = f"{numero}. {titre_s}"
            section_courante = (numero, titre_s)
            if numero == "0":
                continue  # titre + tableau de métadonnées du haut de page : ignorés
            for i, morceau in enumerate(regrouper(paras)):
                suffixe = "" if i == 0 else f"_{chr(97 + i)}"
                elements.append(
                    nouvel_element(
                        meta, n, f"{doc_id}_p{n}_ocr{numero}{suffixe}", "texte_ocr", section, morceau,
                        chemin_page=rel_page,
                    )
                )
    return elements


def extraire_image(chemin: Path, meta, ligne, dossier_figures: Path, sortie: Path):
    doc_id = meta["document_id"]
    cible = dossier_figures / f"{doc_id}{chemin.suffix.lower()}"
    shutil.copyfile(chemin, cible)
    description = f"{ligne['titre']}. {ligne['elements_visuels']}"
    rel = cible.relative_to(sortie).as_posix()
    return [
        nouvel_element(
            meta, 1, f"{doc_id}_p1_img1", "image", "Image", description,
            chemin_page=rel, chemin_image=rel, indexer_image=True,
        )
    ]


# --------------------------------------------------------------------------- orchestration
def ingerer(corpus: Path, sortie: Path, moteur_ocr: str = "tesseract") -> list[dict]:
    inventaire = lire_inventaire(corpus)
    if sortie.exists():
        shutil.rmtree(sortie)
    dossier_figures, dossier_pages = sortie / "figures", sortie / "pages"
    dossier_figures.mkdir(parents=True)
    dossier_pages.mkdir(parents=True)

    elements: list[dict] = []
    for _, ligne in inventaire.iterrows():
        meta = metadonnees(ligne)
        chemin = corpus / ligne["fichier"]
        if not chemin.exists():
            print(f"  [!] fichier introuvable : {chemin}")
            continue
        fmt = ligne["format"]
        if fmt == "image":
            nouveaux = extraire_image(chemin, meta, ligne, dossier_figures, sortie)
        else:
            with pymupdf.open(chemin) as doc:
                if fmt == "pdf_scanne":
                    nouveaux = extraire_pdf_scanne(doc, meta, dossier_pages, sortie, moteur_ocr)
                else:
                    nouveaux = extraire_pdf_texte(doc, meta, dossier_figures, dossier_pages, sortie)
        print(f"  {meta['document_id']:<34} {fmt:<11} -> {len(nouveaux):>3} éléments")
        elements.extend(nouveaux)

    ids = [e["element_id"] for e in elements]
    doublons = {i for i in ids if ids.count(i) > 1}
    if doublons:
        raise ValueError(f"element_id en double : {sorted(doublons)}")

    with open(sortie / "elements.jsonl", "w", encoding="utf-8") as f:
        for e in elements:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return elements
