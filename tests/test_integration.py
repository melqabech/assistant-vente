"""Nécessite docker compose up (Kafka, Qdrant, MongoDB, PostgreSQL). Lancer avec INTEGRATION=1.

À exécuter sur des bases de test : les tables PostgreSQL y sont lues et écrites sous des codes « T-… ».
"""
import os
import threading
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.getenv("INTEGRATION") != "1", reason="bases non démarrées")

from shop import sql  # noqa: E402
from shop.evenements import EvtPrix, EvtStock  # noqa: E402


@pytest.fixture
def code():
    sql.initialiser()
    c = "T-" + uuid.uuid4().hex[:10]
    yield c
    with sql.connexion() as x:
        x.execute("delete from lignes_commande where code=%s", [c])
        for t in ("prix_courant", "stock_courant", "prix_historique"):
            x.execute(f"delete from {t} where code=%s", [c])


def poser(code, prix, stock, v=1):
    with sql.connexion() as c:
        sql.appliquer_prix(c, [EvtPrix(type="prix", code=code, prix=prix, date="2026-01-01", version=v)])
        sql.appliquer_stock(c, [EvtStock(type="stock", code=code, quantite=stock, version=v)])


def test_un_vieux_prix_n_ecrase_pas(code):
    poser(code, 2, 5, v=10)
    poser(code, 9, 9, v=3)
    assert sql.vifs([code])[code]["prix"] == 2 and sql.vifs([code])[code]["stock"] == 5


def test_prix_change_avant_validation(code):
    poser(code, 2, 5)
    poser(code, 2.5, 5, v=2)
    with pytest.raises(sql.PrixModifie):
        sql.passer_commande("t", [{"code": code, "nom": "x", "quantite": 1}], 2.0, uuid.uuid4().hex)
    assert sql.vifs([code])[code]["stock"] == 5


def test_double_clic_une_seule_commande(code):
    poser(code, 2, 5)
    cle, l = uuid.uuid4().hex, [{"code": code, "nom": "x", "quantite": 1}]
    assert sql.passer_commande("t", l, 2.0, cle)["id"] == sql.passer_commande("t", l, 2.0, cle)["id"]
    assert sql.vifs([code])[code]["stock"] == 4


def test_pas_de_survente(code):
    """20 clients simultanés pour 5 articles : 5 commandes, jamais plus."""
    poser(code, 2, 5)
    ok, refus = [], []

    def acheter(i):
        try:
            ok.append(sql.passer_commande(f"t{i}", [{"code": code, "nom": "x", "quantite": 1}], 2.0, uuid.uuid4().hex))
        except sql.StockInsuffisant:
            refus.append(i)
    fils = [threading.Thread(target=acheter, args=(i,)) for i in range(20)]
    [f.start() for f in fils]; [f.join() for f in fils]
    assert len(ok) == 5 and len(refus) == 15 and sql.vifs([code])[code]["stock"] == 0


def test_isolation_des_clients(code):
    poser(code, 2, 5)
    a, b = "a" + uuid.uuid4().hex, "b" + uuid.uuid4().hex
    sql.passer_commande(a, [{"code": code, "nom": "x", "quantite": 1}], 2.0, uuid.uuid4().hex)
    assert len(sql.commandes_du_client(a)) == 1 and sql.commandes_du_client(b) == []
