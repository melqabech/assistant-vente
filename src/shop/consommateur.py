"""Consommateur Kafka : applique les événements du catalogue aux trois bases.

Livraison « au moins une fois » : le décalage Kafka n'est validé qu'après l'écriture. Un lot rejoué,
un doublon ou un message en retard ne changent pas l'état final, car chaque écriture est versionnée.
Qdrant est toujours réécrit à partir de l'état relu dans PostgreSQL, jamais à partir du message.
"""
import json
import signal
import time

from confluent_kafka import Consumer

from . import config, controle_fiches, documents, evenements, sql, vecteurs


def appliquer(lot: list[tuple[str, object]], collection: str = config.COLLECTION) -> dict:
    prix = [e for s, e in lot if s == config.SUJET_PRIX]
    stock = [e for s, e in lot if s == config.SUJET_STOCK]
    fiches = {}
    for s, e in lot:
        if s == config.SUJET_FICHES and (e.code not in fiches or e.version >= fiches[e.code]["version"]):
            fiches[e.code] = e.model_dump()
    with sql.connexion() as c:
        if prix:
            sql.appliquer_prix(c, prix)
        if stock:
            sql.appliquer_stock(c, stock)
    recalcules = 0
    if fiches:
        avant = documents.fiches(fiches)
        for f in fiches.values():
            f["empreinte"] = vecteurs.empreinte(f)
            f["alertes"] = controle_fiches.alertes(f)
        documents.enregistrer_fiches(list(fiches.values()))
        apres = documents.fiches(fiches)
        # On réindexe tout ce qui vient d'être lu ; un arrêt entre MongoDB et Qdrant est donc réparé au rejeu.
        change = [f for c_, f in apres.items()]
        recalcules = sum(1 for f in change if avant.get(f["code"], {}).get("empreinte") != f["empreinte"])
        vecteurs.indexer(change, _charges(sql.vifs(apres)), collection)
    codes = ({e.code for e in prix} | {e.code for e in stock}) - set(fiches)
    presents = set(documents.fiches(codes)) if codes else set()
    vecteurs.maj_charges(_charges(sql.vifs(presents)), collection)
    return {"prix": len(prix), "stock": len(stock), "fiches": len(fiches), "vecteurs": recalcules}


def _charges(vifs: dict) -> dict:
    return {c: {"prix": v["prix"], "stock": v["stock"], "promo": bool(v["promo"])} for c, v in vifs.items()}


def boucle(arret_si_vide: float | None = None, taille: int = 500, apres_lot=None) -> dict:
    conso = Consumer({"bootstrap.servers": config.KAFKA, "group.id": "indexation", "enable.auto.commit": False,
                      "auto.offset.reset": "earliest",
                      # après un arrêt brutal, le remplaçant reprend au bout de 10 s au lieu de 45 s
                      "session.timeout.ms": 10_000, "heartbeat.interval.ms": 3_000})
    conso.subscribe(config.SUJETS)
    rejets = evenements.producteur()
    total = {"prix": 0, "stock": 0, "fiches": 0, "vecteurs": 0, "rejets": 0}
    continuer = [True]
    try:
        signal.signal(signal.SIGTERM, lambda *_: continuer.__setitem__(0, False))
    except ValueError:
        pass
    dernier = time.time()
    try:
        while continuer[0]:
            messages = conso.consume(taille, timeout=0.5)
            lot = []
            for msg in messages:
                if msg.error():
                    continue
                e, motif = evenements.valider(msg.topic(), msg.value())
                if e is None:
                    rejets.produce(config.SUJET_REJETS, key=msg.key(), value=json.dumps(
                        {"sujet": msg.topic(), "motif": motif, "message": (msg.value() or b"").decode("utf-8", "replace")[:2000]},
                        ensure_ascii=False))
                    total["rejets"] += 1
                else:
                    lot.append((msg.topic(), e))
            if lot:
                for k, v in appliquer(lot).items():
                    total[k] += v
            if messages:
                rejets.flush(30)
                if apres_lot:
                    apres_lot(total)
                conso.commit(asynchronous=False)
                dernier = time.time()
            elif arret_si_vide and time.time() - dernier > arret_si_vide:
                break
    finally:
        conso.close()
    return total


if __name__ == "__main__":
    evenements.creer_sujets()
    sql.initialiser()
    documents.initialiser()
    vecteurs.creer_collection()
    print("consommateur prêt", flush=True)
    boucle(apres_lot=lambda t: print(t, flush=True))
