"""Schémas des événements du catalogue et producteur Kafka."""
import json
import time
from typing import Literal

from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import config


class EvtPrix(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["prix"]
    code: str = Field(min_length=3)
    prix: float = Field(gt=0, lt=10_000)
    promo: bool = False
    prix_reference: float | None = None
    date: str
    version: int = Field(ge=1)


class EvtStock(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["stock"]
    code: str = Field(min_length=3)
    quantite: int = Field(ge=0)
    date: str = ""
    version: int = Field(ge=1)


class EvtFiche(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: Literal["fiche"] = "fiche"
    code: str = Field(min_length=3)
    nom: str = Field(min_length=1)
    allergenes: dict[str, Literal["contient", "traces", "non_declare", "inconnu"]]
    version: int = Field(default=1, ge=1)


MODELES = {config.SUJET_PRIX: EvtPrix, config.SUJET_STOCK: EvtStock, config.SUJET_FICHES: EvtFiche}
SUJET_DU_TYPE = {"prix": config.SUJET_PRIX, "stock": config.SUJET_STOCK, "fiche": config.SUJET_FICHES}


def valider(sujet: str, brut: bytes):
    """Renvoie (événement, None) ou (None, motif du rejet)."""
    try:
        return MODELES[sujet].model_validate_json(brut), None
    except (ValidationError, KeyError) as e:
        return None, str(e).splitlines()[0][:200]


def creer_sujets(partitions: int = 3) -> None:
    admin = AdminClient({"bootstrap.servers": config.KAFKA})
    existants = admin.list_topics(timeout=20).topics
    nouveaux = [NewTopic(s, partitions, 1) for s in [*config.SUJETS, config.SUJET_REJETS] if s not in existants]
    for f in admin.create_topics(nouveaux).values() if nouveaux else []:
        f.result(20)


def vider_sujets() -> None:
    """Repart de sujets vides (démonstration et tests)."""
    admin = AdminClient({"bootstrap.servers": config.KAFKA})
    presents = [s for s in [*config.SUJETS, config.SUJET_REJETS] if s in admin.list_topics(timeout=20).topics]
    for f in admin.delete_topics(presents).values() if presents else []:
        f.result(20)
    time.sleep(3)
    creer_sujets()


def producteur() -> Producer:
    return Producer({"bootstrap.servers": config.KAFKA, "enable.idempotence": True, "linger.ms": 20,
                     "compression.type": "lz4"})


def publier(prod: Producer, evenements) -> int:
    """La clé est le code produit : l'ordre est gardé pour un même produit."""
    n = 0
    for e in evenements:
        while True:
            try:
                prod.produce(SUJET_DU_TYPE[e["type"]], key=e["code"], value=json.dumps(e, ensure_ascii=False))
                break
            except BufferError:
                prod.poll(0.5)
        prod.poll(0)
        n += 1
    prod.flush(60)
    return n
