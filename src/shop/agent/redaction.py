"""Mise en mots. Tout ce que lit le client est écrit par le code à partir des faits relus en base."""
import re

from .. import allergenes


def lisible(ingredients: str) -> str:
    """Retire les balises et les soulignés qui marquent les allergènes dans Open Food Facts."""
    return re.sub(r"<[^>]+>|_", "", ingredients)


def euros(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " €"


def ligne_produit(i: int, p: dict) -> str:
    morceaux = [f"{i}. **{p['nom']}**" + (f" ({p['marque']})" if p.get("marque") else "")]
    if p.get("quantite"):
        morceaux.append(p["quantite"])
    prix = euros(p["prix"])
    if p.get("promo") and p.get("prix_reference") and p["prix_reference"] > p["prix"]:
        prix += f" en promotion (au lieu de {euros(p['prix_reference'])})"
    morceaux.append(prix)
    if p.get("nutriscore"):
        morceaux.append(f"Nutri-Score {p['nutriscore'].upper()}")
    if p["stock"] <= 5:
        morceaux.append(f"plus que {p['stock']} en stock")
    return ", ".join(morceaux)


def avertissement(allergies: list[str]) -> str:
    noms = ", ".join(allergenes.NOMS[a] for a in allergies)
    return (f"Exclusion prise en compte : {noms}. Ces produits n'en mentionnent ni dans leur liste d'ingrédients "
            "ni en traces. Vérifiez toujours l'emballage.")


def fait(p: dict) -> dict:
    """Trace vérifiable : ce que le client a lu, et de quand date le prix."""
    return {"code": p["code"], "nom": p["nom"], "prix": p["prix"], "stock": p["stock"], "date_prix": p.get("date_releve")}
