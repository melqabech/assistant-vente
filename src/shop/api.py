"""API de l'assistant."""
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from . import config, documents, sql, vecteurs
from .agent import graphe

app = FastAPI(title="Assistant de vente", version="1.0")


class Message(BaseModel):
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[\w-]+$")
    message: str = Field(min_length=1, max_length=500)


@app.post("/chat")
def chat(m: Message, x_client_id: str = Header(min_length=1, max_length=64, pattern=r"^[\w-]+$")):
    """L'identité vient de l'en-tête posé par le site après connexion, jamais du texte du client."""
    r = graphe.discuter(m.session_id, x_client_id, m.message)
    return {"reponse": r["reponse"], "faits": r["faits"], "action": r["demande"]["action"], "duree_s": r["duree_s"],
            "panier": r["memoire"]["panier"]}


@app.get("/produits/{code}")
def produit(code: str):
    f = documents.fiches([code]).get(code)
    if not f:
        raise HTTPException(404, "produit inconnu")
    return {**{k: f.get(k) for k in ("code", "nom", "marque", "allergenes", "labels", "nutriscore", "alertes")}, **sql.vifs([code])[code]}


@app.get("/sante")
def sante():
    etat = {}
    for nom, f in {"mongo": lambda: documents.base().command("ping"), "qdrant": lambda: vecteurs.client().count(config.COLLECTION).count,
                   "postgres": lambda: sql.vifs(["0"])}.items():
        try:
            f()
            etat[nom] = "ok"
        except Exception as e:  # noqa: BLE001 : on veut l'état de chaque brique
            etat[nom] = type(e).__name__
    return {"statut": "ok" if set(etat.values()) == {"ok"} else "degrade", **etat}
