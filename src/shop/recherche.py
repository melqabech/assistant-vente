"""Recherche hybride (sens + mots) dans Qdrant, avec filtres, puis relecture des faits dans PostgreSQL."""
from collections import Counter

from qdrant_client import models as m

from . import config, documents, sql, vecteurs

ORDRE = "abcde"
# Réglé sur 325 catégories : sur des noms de produits, les mots comptent plus que le sens, qui sert de filet.
POIDS_SENS = 0.2


def filtre(c: dict, stock: bool = True) -> m.Filter:
    doit, jamais = [], []
    if stock:
        doit.append(m.FieldCondition(key="stock", range=m.Range(gt=0)))
    if c.get("prix_max"):
        doit.append(m.FieldCondition(key="prix", range=m.Range(lte=c["prix_max"] + 1e-6)))
    for l in c.get("labels", []):
        doit.append(m.FieldCondition(key="labels", match=m.MatchValue(value=l)))
    if c.get("nutriscore_max"):
        ok = list(ORDRE[:ORDRE.index(c["nutriscore_max"]) + 1])
        doit.append(m.FieldCondition(key="nutriscore", match=m.MatchAny(any=ok)))
    if c.get("marque"):
        doit.append(m.FieldCondition(key="marque_norm", match=m.MatchValue(value=vecteurs.sans_accents(c["marque"]))))
    if c.get("allergenes"):
        jamais.append(m.FieldCondition(key="exclu_allergies", match=m.MatchAny(any=c["allergenes"])))
    return m.Filter(must=doit or None, must_not=jamais or None)


def candidats(texte: str, f: m.Filter | None = None, k: int = 40, mode: str = "hybride",
              collection: str = config.COLLECTION) -> list[dict]:
    v = vecteurs.vectoriser([texte])[0]
    q = vecteurs.client()
    if mode == "sens":
        r = q.query_points(collection, query=v["dense"], using="dense", query_filter=f, limit=k)
    elif mode == "mots":
        r = q.query_points(collection, query=v["mots"], using="mots", query_filter=f, limit=k)
    else:
        r = q.query_points(collection, prefetch=[m.Prefetch(query=v["dense"], using="dense", filter=f, limit=k),
                                                 m.Prefetch(query=v["mots"], using="mots", filter=f, limit=k)],
                           query=m.RrfQuery(rrf=m.Rrf(k=60, weights=[POIDS_SENS, 1.0])), limit=k)
    return [{**p.payload, "score": p.score} for p in r.points]


def trouver(c: dict, n: int = 10) -> list[dict]:
    """Produits conformes à tous les critères, par pertinence ; prix et stock relus à l'instant dans PostgreSQL."""
    texte = c.get("produit") or c.get("marque") or ""
    if not texte:
        return []
    cands = candidats(texte, filtre(c))
    codes = [p["code"] for p in cands]
    fiches, vifs = documents.fiches(codes), sql.vifs(codes)
    res = [{**fiches[x], **vifs[x]} for x in codes if x in fiches]
    return [p for p in res if conforme(p, p, c)][:n]


def rayon_commun(produits: list[dict]) -> str | None:
    """Catégorie la plus partagée (au moins 70 %) des produits jugés pertinents, la plus précise en cas d'égalité."""
    if len(produits) < 3:
        return None
    n = Counter(c for p in produits for c in set(p["categories"]))
    communes = {c for c, k in n.items() if k >= 0.7 * len(produits)}
    rang = {c: max(p["categories"].index(c) for p in produits if c in p["categories"]) for c in communes}
    return max(communes, key=lambda c: (n[c], rang[c]), default=None)


def tout_le_rayon(rayon: str, c: dict) -> list[dict]:
    """Tous les produits conformes d'un rayon, dans l'ordre demandé : « le moins cher » se cherche sur tout le rayon."""
    f = filtre(c)
    f.must = [*(f.must or []), m.FieldCondition(key="categories", match=m.MatchValue(value=rayon))]
    points, _ = vecteurs.client().scroll(config.COLLECTION, scroll_filter=f, limit=1000, with_payload=["code"])
    codes = [p.payload["code"] for p in points]
    fiches, vifs = documents.fiches(codes), sql.vifs(codes)
    return ordonner([p for p in ({**fiches[x], **vifs[x]} for x in codes if x in fiches) if conforme(p, p, c)], c["tri"])


def ordonner(produits: list[dict], tri: str) -> list[dict]:
    """Le tri demandé par le client est un calcul, pas une appréciation du modèle."""
    cle = {"prix": lambda p: p["prix"], "nutriscore": lambda p: p.get("nutriscore") or "z",
           "proteines": lambda p: -p.get("nutrition_100g", {}).get("proteins", -1),
           "sucre": lambda p: p.get("nutrition_100g", {}).get("sugars", 1e9)}.get(tri)
    return sorted(produits, key=cle) if cle else produits


def conforme(f: dict, v: dict, c: dict) -> bool:
    """Dernier contrôle, sur les faits relus : l'index ne sert qu'à trouver des candidats."""
    if not v or v.get("prix") is None or v["stock"] <= 0:
        return False
    if c.get("prix_max") and v["prix"] > c["prix_max"] + 1e-6:
        return False
    if any(f["allergenes"].get(a) != "non_declare" for a in c.get("allergenes", [])):
        return False
    if any(a in f.get("alertes", []) for a in c.get("allergenes", [])):
        return False
    if any(l not in f["labels"] for l in c.get("labels", [])):
        return False
    if c.get("nutriscore_max") and (not f["nutriscore"] or f["nutriscore"] > c["nutriscore_max"]):
        return False
    return True
