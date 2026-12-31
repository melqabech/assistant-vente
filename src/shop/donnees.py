"""Construit le catalogue et le flux d'événements à partir des données ouvertes.

Réel : fiches (Open Food Facts) et prix relevés dans un même magasin (Open Prices), licence ODbL.
Simulé : les stocks (graine fixe), car aucun magasin ne les publie.
"""
import json
import random
from pathlib import Path

import duckdb

from . import allergenes, config

LABELS = {
    "en:organic": "bio", "en:eu-organic": "bio", "fr:ab-agriculture-biologique": "bio",
    "en:vegan": "vegan", "en:vegetarian": "vegetarien", "en:halal": "halal",
    "en:no-added-sugar": "sans_sucres_ajoutes", "en:made-in-france": "fabrique_en_france",
    "en:no-gluten": "sans_gluten", "en:no-lactose": "sans_lactose", "en:fair-trade": "equitable",
}


def noms_categories(taxonomie: Path) -> dict[str, str]:
    """Identifiant de catégorie Open Food Facts -> nom français."""
    noms, courant, fr = {}, None, None
    for ligne in taxonomie.read_text(encoding="utf-8").splitlines() + [""]:
        if not ligne.strip():
            if courant and fr:
                noms[courant] = fr
            courant = fr = None
        elif ligne.startswith("en: ") and courant is None:
            nom = ligne[4:].split(",")[0].strip()
            courant = "en:" + allergenes.normaliser(nom).replace("'", "-").replace(" ", "-").replace("&", "and")
        elif ligne.startswith("fr: "):
            fr = ligne[4:].split(",")[0].strip()
    return noms


def _fiche(r: dict, categories: dict[str, str]) -> dict:
    cats = [str(c) for c in (r["categories_tags"] if r["categories_tags"] is not None else [])]
    ingredients = r["ingredients_fr"] or r["ingredients"]
    st = allergenes.statuts(r["allergens_tags"], r["traces_tags"], ingredients)
    ns = r["nutriscore_grade"] if r["nutriscore_grade"] in tuple("abcde") else None
    nutri = {n["n"]: round(float(n["v"]), 2) for n in (r["nutri"] if r["nutri"] is not None else []) if n["v"] is not None}
    marques = [m.strip() for m in (r["marques"] or "").split(",") if m.strip()]
    return {
        "code": r["code"], "nom": r["nom"].strip()[:140], "nom_generique": (r["nom_generique"] or "").strip()[:200],
        "marque": marques[0] if marques else "", "marques": marques[:4], "quantite": (r["quantite"] or "").strip()[:40],
        "categories": cats, "categories_fr": [categories[c] for c in cats if c in categories][-5:],
        "ingredients": (ingredients or "").strip()[:1500], "allergenes": st,
        "labels": sorted({LABELS[t] for t in (r["labels_tags"] if r["labels_tags"] is not None else []) if t in LABELS}),
        "nutriscore": ns, "nutrition_100g": nutri, "popularite": int(r["unique_scans_n"] or 0),
        "source": "Open Food Facts (ODbL)",
    }


def construire(brut: Path, graine: int = 20260426) -> tuple[list[dict], list[dict]]:
    c = duckdb.connect()
    prix = c.execute(f"""
        select product_code code, price::double prix, coalesce(price_is_discounted,false) promo,
               price_without_discount::double prix_reference, date::varchar date, id
        from read_parquet('{brut / 'prices.parquet'}')
        where location_id=? and currency='EUR' and type='PRODUCT' and duplicate_of is null
          and product_code is not null and price>0 and date between ? and ?
        order by date,id""", [config.MAGASIN_OPEN_PRICES, config.DEBUT, config.FIN]).df()
    c.register("codes", prix[["code"]].drop_duplicates())
    fiches = c.execute(f"""select f.* from read_parquet('{brut / 'fr.parquet'}') f join codes using(code)
                           where length(trim(coalesce(nom,'')))>=3 order by code""").df()
    fiches = fiches.astype(object).where(fiches.notna(), None)
    cats = noms_categories(brut / "categories.txt")
    catalogue = [_fiche(r, cats) for r in fiches.to_dict("records")]
    connus = {f["code"] for f in catalogue}

    evenements, seq = [], 0
    for r in prix.itertuples():
        if r.code not in connus:
            continue
        seq += 1
        ref = None if r.prix_reference != r.prix_reference else round(r.prix_reference, 2)
        evenements.append({"type": "prix", "code": r.code, "prix": round(r.prix, 2), "promo": bool(r.promo),
                           "prix_reference": ref, "date": r.date, "version": seq, "source": "Open Prices (ODbL)"})
    alea = random.Random(graine)
    dates = {}
    for e in evenements:
        dates.setdefault(e["code"], e["date"])
    for code in sorted(connus & set(dates)):
        seq += 1
        q = 0 if alea.random() < 0.08 else 1 + min(int(alea.expovariate(1 / 18)), 120)
        evenements.append({"type": "stock", "code": code, "quantite": q, "date": dates[code],
                           "version": seq, "source": "simulé"})
    return catalogue, evenements


def ecrire(brut: Path, sortie: Path = config.DONNEES) -> None:
    catalogue, evenements = construire(brut)
    sortie.mkdir(parents=True, exist_ok=True)
    for nom, lignes in (("catalogue.jsonl", catalogue), ("evenements.jsonl", evenements)):
        with open(sortie / nom, "w", encoding="utf-8") as f:
            for x in lignes:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(len(catalogue), "fiches,", len(evenements), "événements")


def lire(nom: str, dossier: Path = config.DONNEES) -> list[dict]:
    with open(dossier / nom, encoding="utf-8") as f:
        return [json.loads(x) for x in f]


if __name__ == "__main__":
    import sys
    ecrire(Path(sys.argv[1]))
