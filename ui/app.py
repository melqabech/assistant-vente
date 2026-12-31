"""Démonstration : la conversation à gauche, les faits vérifiables à droite."""
import os
import uuid

import httpx
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
st.set_page_config(page_title="Assistant de vente", page_icon="🛒", layout="wide")
st.title("Assistant de vente, épicerie en ligne")
st.caption("Boutique fictive. Fiches Open Food Facts et prix Open Prices réels (ODbL), rejoués de janvier à avril 2026. Stocks simulés.")

if "sid" not in st.session_state:
    st.session_state.update(sid=uuid.uuid4().hex, tours=[])

gauche, droite = st.columns([3, 2])
question = st.chat_input("Ex. : des biscuits au chocolat à moins de 2 €, mon fils est allergique aux arachides")
if question:
    try:
        r = httpx.post(f"{API}/chat", json={"session_id": st.session_state.sid, "message": question[:500]},
                       headers={"X-Client-Id": "demo"}, timeout=180)
        r.raise_for_status()
        st.session_state.tours.append((question, r.json()))
    except httpx.HTTPError as e:
        st.error(f"L'assistant est indisponible : {type(e).__name__}")

with gauche:
    for q, r in st.session_state.tours:
        st.chat_message("user").write(q)
        st.chat_message("assistant").markdown(r["reponse"].replace("\nTotal", "\n\nTotal").replace("\n", "  \n"))
with droite:
    st.subheader("Faits relus en base")
    if st.session_state.tours:
        r = st.session_state.tours[-1][1]
        faits = next((t["faits"] for _, t in reversed(st.session_state.tours) if t["faits"]), [])
        st.write(f"Action comprise : `{r['action']}`, réponse en {str(r['duree_s']).replace('.', ',')} s")
        if faits:
            st.dataframe([{"Produit": f["nom"], "Prix (€)": f["prix"], "Stock": f["stock"], "Prix relevé le": f["date_prix"]} for f in faits],
                         hide_index=True, width="stretch")
        if r["panier"]:
            st.subheader("Panier")
            st.dataframe([{"Produit": l["nom"], "Quantité": l["quantite"]} for l in r["panier"]], hide_index=True, width="stretch")
