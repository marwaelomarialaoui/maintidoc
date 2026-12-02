"""Page de test Streamlit : question + photo -> 5 meilleurs résultats.

Lancer (l'API doit tourner) :  streamlit run src/app.py
"""
import os
from urllib.parse import quote
from pathlib import Path

import httpx
import streamlit as st
import yaml

API = os.getenv("API_URL", "http://localhost:8000")
UTILISATEURS = yaml.safe_load(
    (Path(__file__).resolve().parent.parent / "config" / "utilisateurs.yaml").read_text(encoding="utf-8")
)["utilisateurs"]

st.set_page_config(page_title="MaintiDoc – recherche", layout="wide")
st.title("MaintiDoc – recherche documentaire multimodale")

with st.sidebar:
    utilisateur = st.selectbox("Utilisateur (fictif)", list(UTILISATEURS))
    st.caption("Groupes : " + ", ".join(UTILISATEURS[utilisateur]["groupes"]))
    config = st.radio("Configuration", ["texte_images", "texte"],
                      format_func=lambda c: "Texte + images (RRF)" if c == "texte_images" else "Texte seul")
    st.divider()
    st.subheader("Ouvrir une page")
    doc = st.text_input("document_id", "21_manuel_general")
    page = st.number_input("page", 1, 50, 1)
    ouvrir = st.button("Ouvrir")

entetes = {"X-Utilisateur": utilisateur}


def appeler(methode, chemin, **kw):
    """Appelle l'API ; affiche un message clair si elle n'est pas lancée."""
    try:
        return httpx.request(methode, f"{API}{chemin}", headers=entetes, timeout=120, **kw)
    except httpx.ConnectError:
        st.error("API injoignable : lancez  uvicorn src.api:app --port 8000")
        st.stop()

if ouvrir:
    doc = doc.strip()
    r = appeler("GET", f"/page/{quote(doc, safe='')}/{int(page)}")
    if r.status_code == 200:
        st.image(r.content, caption=f"{doc} – page {int(page)}")
    elif r.status_code == 403:
        st.error(f"⛔ Accès refusé : {utilisateur} n'a pas le droit d'ouvrir « {doc} ».")
    else:
        st.warning(f"Erreur {r.status_code} : {r.text}")

question = st.text_input("Question", "Que signifie le voyant orange ?")
photo = st.file_uploader("Photo (facultatif)", type=["jpg", "jpeg", "png"])

if st.button("Rechercher", type="primary"):
    fichiers = {"photo": (photo.name, photo.getvalue(), photo.type)} if photo else None
    r = appeler("POST", "/search", data={"question": question, "config": config, "k": 5}, files=fichiers)
    if r.status_code != 200:
        st.error(f"Erreur {r.status_code} : {r.json().get('detail', r.text)}")
        st.stop()
    resultats = r.json()["resultats"]
    st.success(f"{len(resultats)} résultats pour {utilisateur} ({'avec photo' if photo else 'sans photo'})")
    for x in resultats:
        c1, c2 = st.columns([1, 3])
        with c1:
            img = appeler("GET", f"/element/{x['element_id']}/image")
            if img.status_code == 200:
                st.image(img.content, use_container_width=True)
        with c2:
            st.markdown(f"**{x['rang']}. {x['document_id']} – page {x['page']}** · {x['type_element']} · {x['section']}")
            st.write(x["extrait"])
            st.caption(f"élément : {x['element_id']} · score RRF {x['score_rrf']} · listes : {', '.join(x['listes'])}")
        st.divider()
