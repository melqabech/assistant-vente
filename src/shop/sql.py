"""PostgreSQL : ce qui doit être exact au moment où on parle (prix, stock, commandes)."""
import json
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from . import config

SCHEMA = """
create table if not exists prix_courant(
  code text primary key, prix numeric(10,2) not null check (prix>0), promo boolean not null default false,
  prix_reference numeric(10,2), date_releve date, version bigint not null, maj timestamptz not null default now());
create table if not exists prix_historique(
  code text, version bigint, prix numeric(10,2), promo boolean, date_releve date, primary key(code,version));
create table if not exists stock_courant(
  code text primary key, quantite int not null check (quantite>=0), version bigint not null);
create table if not exists commandes(
  id bigserial primary key, client_id text not null, cree timestamptz not null default now(),
  total numeric(10,2) not null, statut text not null default 'confirmée', cle_idempotence text unique);
create table if not exists lignes_commande(
  commande_id bigint references commandes(id), code text, nom text, quantite int check (quantite>0),
  prix_unitaire numeric(10,2), primary key(commande_id, code));
create index if not exists idx_commandes_client on commandes(client_id, cree desc);
"""


@contextmanager
def connexion():
    with psycopg.connect(config.POSTGRES, row_factory=dict_row) as c:
        yield c


def initialiser(vider: bool = False) -> None:
    with connexion() as c:
        if vider:
            c.execute("drop table if exists lignes_commande, commandes, prix_courant, prix_historique, stock_courant")
        c.execute(SCHEMA)


def appliquer_prix(c, evts) -> None:
    """Idempotent et insensible à l'ordre : une version plus ancienne n'écrase jamais une plus récente."""
    with c.cursor() as cur:
        cur.executemany("""insert into prix_historique values(%(code)s,%(version)s,%(prix)s,%(promo)s,%(date)s)
                           on conflict do nothing""", [e.model_dump() for e in evts])
        cur.executemany("""insert into prix_courant(code,prix,promo,prix_reference,date_releve,version)
            values(%(code)s,%(prix)s,%(promo)s,%(prix_reference)s,%(date)s,%(version)s)
            on conflict(code) do update set prix=excluded.prix, promo=excluded.promo,
              prix_reference=excluded.prix_reference, date_releve=excluded.date_releve,
              version=excluded.version, maj=now()
            where excluded.version > prix_courant.version""", [e.model_dump() for e in evts])


def appliquer_stock(c, evts) -> None:
    with c.cursor() as cur:
        cur.executemany("""insert into stock_courant values(%(code)s,%(quantite)s,%(version)s)
            on conflict(code) do update set quantite=excluded.quantite, version=excluded.version
            where excluded.version > stock_courant.version""", [e.model_dump() for e in evts])


def vifs(codes, c=None) -> dict[str, dict]:
    """Prix et stock à l'instant même, pour une liste de produits."""
    codes = list(codes)
    if not codes:
        return {}
    req = """select u.code, p.prix::float8 prix, p.promo, p.prix_reference::float8 prix_reference,
                    p.date_releve::text date_releve, coalesce(s.quantite,0) stock
             from unnest(%s::text[]) u(code) left join prix_courant p using(code) left join stock_courant s using(code)"""
    if c is not None:
        lignes = c.execute(req, [codes]).fetchall()
    else:
        with connexion() as c2:
            lignes = c2.execute(req, [codes]).fetchall()
    return {l.pop("code"): l for l in lignes}


class StockInsuffisant(Exception):
    pass


class PrixModifie(Exception):
    pass


def passer_commande(client_id: str, lignes: list[dict], total_annonce: float, cle: str) -> dict:
    """Une seule transaction : stock verrouillé, prix relus, total comparé à celui annoncé au client."""
    with connexion() as c:
        deja = c.execute("select id,total::float8 total from commandes where cle_idempotence=%s", [cle]).fetchone()
        if deja:
            return deja
        codes = sorted(l["code"] for l in lignes)
        stocks = {r["code"]: r["quantite"] for r in c.execute(
            "select code,quantite from stock_courant where code=any(%s) order by code for update", [codes])}
        for l in lignes:
            if stocks.get(l["code"], 0) < l["quantite"]:
                raise StockInsuffisant(l["nom"])
        v = vifs(codes, c)
        if any(v[l["code"]]["prix"] is None for l in lignes):
            raise PrixModifie("prix indisponible")
        total = round(sum(v[l["code"]]["prix"] * l["quantite"] for l in lignes), 2)
        if abs(total - total_annonce) > 0.004:
            raise PrixModifie(f"{total:.2f}")
        cmd = c.execute("""insert into commandes(client_id,total,cle_idempotence) values(%s,%s,%s)
                           returning id,total::float8 total""", [client_id, total, cle]).fetchone()
        for l in lignes:
            c.execute("insert into lignes_commande values(%s,%s,%s,%s,%s)",
                      [cmd["id"], l["code"], l["nom"], l["quantite"], v[l["code"]]["prix"]])
            c.execute("update stock_courant set quantite=quantite-%s where code=%s", [l["quantite"], l["code"]])
        return cmd


def commandes_du_client(client_id: str) -> list[dict]:
    """Toujours filtré par l'identité de la session, jamais par un numéro donné dans la conversation."""
    with connexion() as c:
        return c.execute("""select id, total::float8 total, statut, cree::date::text date,
            (select count(*) from lignes_commande l where l.commande_id=commandes.id) articles
            from commandes where client_id=%s order by cree desc limit 5""", [client_id]).fetchall()


def journal(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
