"""État d'une conversation. Tout ce qui engage la boutique est tenu ici par le code, pas par le modèle."""
from typing import Any, TypedDict

VIDE = {"recherche": {}, "affiches": [], "allergies": [], "panier": [], "attente": None}
CRITERES_VIDES = {"produit": "", "marque": "", "prix_max": None, "allergenes": [], "labels": [],
                  "nutriscore_max": None, "tri": "pertinence"}


class Etat(TypedDict, total=False):
    message: str
    client_id: str
    memoire: dict[str, Any]
    demande: dict[str, Any]
    produits: list[dict[str, Any]]
    reponse: str
    faits: list[dict[str, Any]]
    trace: list[str]
