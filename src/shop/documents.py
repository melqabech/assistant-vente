"""MongoDB : fiches produits (champs variables d'un produit à l'autre) et conversations."""
import datetime as dt
from functools import lru_cache

from pymongo import MongoClient, UpdateOne
from pymongo.errors import BulkWriteError

from . import config


@lru_cache
def base():
    return MongoClient(config.MONGO, serverSelectionTimeoutMS=15000)[config.BASE_MONGO]


def initialiser(vider: bool = False) -> None:
    if vider:
        base().client.drop_database(config.BASE_MONGO)
    base().conversations.create_index("maj", expireAfterSeconds=30 * 24 * 3600)


def enregistrer_fiches(fiches: list[dict]) -> None:
    """Idempotent : une fiche plus ancienne n'écrase pas une plus récente."""
    ops = [UpdateOne({"_id": f["code"], "version": {"$lte": f["version"]}}, {"$set": f}, upsert=True) for f in fiches]
    if not ops:
        return
    try:
        base().fiches.bulk_write(ops, ordered=False)
    except BulkWriteError as e:
        # 11000 = la fiche existe déjà dans une version plus récente : c'est le comportement voulu
        if any(x["code"] != 11000 for x in e.details["writeErrors"]):
            raise


def fiches(codes) -> dict[str, dict]:
    return {f["_id"]: f for f in base().fiches.find({"_id": {"$in": list(codes)}})}


def lire_session(sid: str) -> dict | None:
    d = base().conversations.find_one({"_id": sid})
    return d and d["etat"]


def ecrire_session(sid: str, client_id: str, etat: dict, tour: dict) -> None:
    base().conversations.update_one(
        {"_id": sid}, {"$set": {"etat": etat, "client_id": client_id, "maj": dt.datetime.now(dt.timezone.utc)},
                       "$push": {"tours": {"$each": [tour], "$slice": -50}}}, upsert=True)
