"""Index Qdrant : un vecteur de sens et un vecteur de mots-clés par produit, plus des filtres."""
import hashlib
import uuid
from functools import lru_cache

from fastembed import SparseTextEmbedding, TextEmbedding
from qdrant_client import QdrantClient, models as m

from . import allergenes, config


@lru_cache
def client() -> QdrantClient:
    return QdrantClient(url=config.QDRANT, timeout=60)


@lru_cache
def dense() -> TextEmbedding:
    return TextEmbedding(config.MODELE_DENSE)


@lru_cache
def creux() -> SparseTextEmbedding:
    # Les mots vides français sont livrés avec le projet : aucun téléchargement pour cette partie.
    return SparseTextEmbedding(config.MODELE_CREUX, language="french", specific_model_path=str(config.MODELES / "bm25"))


def identifiant(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, code))


def texte(f: dict) -> str:
    """Texte indexé : ni prix ni stock, qui changent sans que le produit change de sens."""
    return ". ".join(x for x in [f["nom"], f.get("nom_generique"), f.get("marque"),
                                 ", ".join(f.get("categories_fr", []))] if x)


def empreinte(f: dict) -> str:
    return hashlib.sha256(texte(f).encode()).hexdigest()


def sans_accents(t: str) -> str:
    return allergenes.normaliser(t)


def vectoriser(textes: list[str]) -> list[dict]:
    d = list(dense().embed(textes, batch_size=64))
    c = list(creux().embed([sans_accents(t) for t in textes]))
    return [{"dense": x.tolist(), "mots": m.SparseVector(indices=y.indices.tolist(), values=y.values.tolist())}
            for x, y in zip(d, c)]


def creer_collection(nom: str = config.COLLECTION, vider: bool = False) -> None:
    q = client()
    if vider and q.collection_exists(nom):
        q.delete_collection(nom)
    if q.collection_exists(nom):
        return
    q.create_collection(nom, vectors_config={"dense": m.VectorParams(size=384, distance=m.Distance.COSINE)},
                        sparse_vectors_config={"mots": m.SparseVectorParams(modifier=m.Modifier.IDF)})
    for champ, typ in [("exclu_allergies", "keyword"), ("labels", "keyword"), ("nutriscore", "keyword"),
                       ("marque_norm", "keyword"), ("prix", "float"), ("stock", "integer"), ("code", "keyword"),
                       ("categories", "keyword")]:
        q.create_payload_index(nom, champ, typ)


def charge_utile(f: dict) -> dict:
    return {"code": f["code"], "nom": f["nom"], "marque": f.get("marque", ""),
            "marque_norm": [sans_accents(x) for x in f.get("marques", [])], "labels": f.get("labels", []),
            "nutriscore": f.get("nutriscore"), "categories": f.get("categories", []),
            "exclu_allergies": allergenes.a_exclure(f["allergenes"]), "popularite": f.get("popularite", 0)}


def indexer(fiches: list[dict], vifs: dict[str, dict], nom: str = config.COLLECTION) -> None:
    """`vifs` : prix et stock courants, lus dans PostgreSQL, ajoutés aux filtres."""
    vecs = vectoriser([texte(f) for f in fiches])
    client().upsert(nom, [m.PointStruct(id=identifiant(f["code"]), vector=v,
                                        payload={**charge_utile(f), **vifs.get(f["code"], {})})
                          for f, v in zip(fiches, vecs)], wait=True)


def maj_charges(charges: dict[str, dict], nom: str = config.COLLECTION) -> None:
    """Met à jour prix et stock sans recalculer de vecteur."""
    if charges:
        client().batch_update_points(nom, [
            m.SetPayloadOperation(set_payload=m.SetPayload(payload=p, points=[identifiant(c)]))
            for c, p in charges.items()], wait=True)
