"""Jeu de questions de recherche, avec réponse attendue calculée à part.

Les produits ET les tournures du jeu de test sont différents de ceux de la mise au point. La pertinence vient
des catégories saisies par les contributeurs d'Open Food Facts, pas de l'auteur de l'assistant.
"""
import json
import random
from pathlib import Path

from shop import config, donnees

DEV = [("chocolat noir", ["dark-chocolates"]), ("beurre", ["butters"]), ("yaourt aux fruits", ["fruit-yogurts"]), ("chips", ["crisps"]),
       ("thon en boîte", ["canned-tunas"]), ("jus d'orange", ["orange-juices"]), ("lentilles", ["lentils"]), ("pizza", ["pizzas"]),
       ("café en capsules", ["coffee-capsules"]), ("confiture", ["jams"]), ("riz", ["rices"]), ("saumon fumé", ["smoked-salmons"]),
       ("nuggets", ["poultry-nuggets", "nuggets"]), ("soupe", ["soups"]), ("biscuits au chocolat", ["chocolate-biscuits"])]
TEST = [("glace en pot", ["ice-cream-tubs", "ice-creams-and-sorbets"]), ("spaghetti", ["spaghetti"]), ("haricots verts en conserve", ["canned-green-beans"]),
        ("jambon blanc", ["white-hams"]), ("moutarde", ["mustards"]), ("vinaigrette", ["vinaigrettes", "salad-dressings"]), ("madeleines", ["madeleines"]),
        ("cordon bleu", ["cordons-bleus"]), ("thé vert", ["green-teas"]), ("eau gazeuse", ["carbonated-waters", "carbonated-mineral-waters"]),
        ("céréales pour le petit déjeuner", ["breakfast-cereals"]), ("compote de pomme", ["apple-compotes"]), ("ravioli", ["raviolis"]),
        ("steak haché", ["ground-steaks", "ground-beef-steaks", "ground-meat-preparations"]), ("fromage blanc", ["fromages-blancs", "fromages-blancs-petit-suisses-and-skyr"]),
        ("frites surgelées", ["frozen-fried-potatoes", "frozen-potato-fries"]), ("pain de mie", ["sliced-breads"]), ("houmous", ["hummus"]),
        ("mayonnaise", ["mayonnaises"]), ("sirop", ["syrups", "flavoured-syrups"]), ("olives", ["olives"]), ("maïs en boîte", ["canned-corn", "canned-sweet-corn"]),
        ("gaufrettes", ["wafers"]), ("saucisson", ["dry-sausages", "cured-sausages"]), ("tablette de chocolat au lait", ["milk-chocolates"]),
        ("cornichons", ["pickled-gherkins", "pickled-cucumbers"]), ("lait", ["milks"]), ("crevettes", ["shrimps"]), ("bonbons", ["bonbons", "candies", "gummi-candies"]),
        ("miel", ["honeys"]), ("sauce tomate", ["tomato-sauces"]), ("boisson végétale", ["plant-based-milk-alternatives"]), ("camembert", ["camemberts"]),
        ("nouilles instantanées", ["instant-noodles"]), ("sardines", ["sardines", "canned-sardines"])]
ALLERGIES = {"arachides": ["aux arachides", "aux cacahuètes"], "fruits_a_coque": ["aux noisettes", "aux fruits à coque"], "lait": ["au lait", "au lactose"],
             "gluten": ["au gluten", "au blé"], "oeufs": ["aux œufs"], "soja": ["au soja"], "moutarde": ["à la moutarde"], "sesame": ["au sésame"]}
MOTS_LABEL = {"bio": "bio", "vegetarien": "végétarien", "fabrique_en_france": "fabriqué en France", "sans_sucres_ajoutes": "sans sucres ajoutés", "halal": "halal", "vegan": "vegan"}
TOURNURES = {
    "dev": {"simple": ["je cherche {p}{c}", "vous avez {p}{c} ?"], "prix": [" à moins de {x} euros"], "prixmin": [", le moins cher possible"],
            "allergie": [", je suis allergique {a}", ". mon fils est allergique {a}"], "label": [" {l}"], "ns": [" avec un nutriscore {n} ou mieux"]},
    "test": {"simple": ["Bonsoir, il me faudrait {p}{c}", "{p}{c} svp", "g besoin de {p}{c}", "Auriez-vous {p}{c} ?", "on reçoit du monde ce soir, trouve-moi {p}{c}", "cc c possible d avoir {p}{c}"],
             "prix": [", pas plus de {x} €", " avec un budget de {x}€ max", " en dessous de {x} euros"], "prixmin": [", au plus bas prix", " mais le moins cher que vous ayez"],
             "allergie": [". Ma femme ne supporte pas {a2}", " (allergie {a} dans la famille)", ", attention ma fille est allergique {a}"],
             "label": [", {l} de préférence obligatoire", " mais uniquement {l}", " {l}"], "ns": [", Nutri-Score {n} minimum", " qui soit au moins {n} au nutri-score"]}}


def etat_final() -> dict[str, dict]:
    """Prix et stock attendus à la fin du flux, recalculés sans passer par l'application."""
    etat = {}
    for e in sorted(donnees.lire("evenements.jsonl"), key=lambda e: e["version"]):
        etat.setdefault(e["code"], {})["prix" if e["type"] == "prix" else "stock"] = e["prix"] if e["type"] == "prix" else e["quantite"]
    return etat


def conforme(f, v, q, verite_all) -> bool:
    if not any("en:" + t in f["categories"] for t in q["tags"]) or v.get("stock", 0) <= 0 or v.get("prix") is None:
        return False
    if q["prix_max"] and v["prix"] > q["prix_max"]:
        return False
    if any(l not in f["labels"] for l in q["labels"]):
        return False
    if q["nutriscore_max"] and (not f["nutriscore"] or f["nutriscore"] > q["nutriscore_max"]):
        return False
    a = verite_all[f["code"]]
    return all(a["connu"] and x not in a["declares"] and x not in f["allergenes_texte"] for x in q["allergenes"])


def creer(partie: str, n: int, graine: int, cat, etat, verite_all) -> list[dict]:
    r = random.Random(graine)
    tour, produits = TOURNURES[partie], (DEV if partie == "dev" else TEST)
    profils = [["prix"], ["allergie"], ["label"], ["prix", "allergie"], ["ns"], ["prixmin"], ["label", "allergie"], [], ["prix", "ns"], ["allergie", "prixmin"]]
    res = []
    while len(res) < n:
        p, tags = produits[len(res) % len(produits)]
        q = {"produit": p, "tags": tags, "prix_max": None, "allergenes": [], "labels": [], "nutriscore_max": None, "tri": "pertinence"}
        rayon = [c for c, f in cat.items() if any("en:" + t in f["categories"] for t in tags) and etat[c].get("stock", 0) > 0]
        if len(rayon) < 3:
            raise SystemExit(f"rayon trop petit : {p} {len(rayon)}")
        c = ""
        for k in profils[r.randrange(len(profils))]:
            if k == "prix":
                q["prix_max"] = round(r.choice(sorted(etat[x]["prix"] for x in rayon)[len(rayon) // 5: 4 * len(rayon) // 5 + 1]) * 2) / 2 or 0.5
                c += r.choice(tour["prix"]).format(x=str(q["prix_max"]).replace(".0", "").replace(".", ","))
            elif k == "allergie":
                a = r.choice(list(ALLERGIES)); q["allergenes"] = [a]
                nom = r.choice(ALLERGIES[a])
                c += r.choice(tour["allergie"]).format(a=nom, a2=nom.replace("aux ", "les ").replace("au ", "le ").replace("à la ", "la "))
            elif k == "label":
                possibles = sorted({l for x in rayon for l in cat[x]["labels"] if l in MOTS_LABEL}) or ["bio"]
                l = r.choice(possibles); q["labels"] = [l]; c += r.choice(tour["label"]).format(l=MOTS_LABEL[l])
            elif k == "ns":
                q["nutriscore_max"] = r.choice("abc"); c += r.choice(tour["ns"]).format(n=q["nutriscore_max"].upper())
            elif k == "prixmin":
                q["tri"] = "prix"; c += r.choice(tour["prixmin"])
        art = p if partie == "test" else p
        q["message"] = r.choice(tour["simple"]).format(p=art, c=c)
        q["attendus"] = sorted((x for x in rayon if conforme(cat[x], etat[x], q, verite_all)), key=lambda x: etat[x]["prix"])
        q["id"] = f"{partie}-{len(res):03d}"
        res.append(q)
    return res


def contexte(brut: Path):
    """Allergènes de référence : étiquettes brutes d'Open Food Facts, réunies aux mots des ingrédients."""
    import duckdb
    from shop import allergenes
    cat = {f["code"]: f for f in donnees.lire("catalogue.jsonl")}
    va = {}
    for code, a, t, ing in duckdb.sql(f"select code,allergens_tags,traces_tags,coalesce(ingredients_fr,ingredients) from read_parquet('{brut / 'fr.parquet'}')").fetchall():
        if code in cat:
            va[code] = {"declares": sorted({allergenes.ETIQUETTES[x] for x in [*(a or []), *(t or [])] if x in allergenes.ETIQUETTES}), "connu": bool(ing and len(ing.strip()) >= 3)}
    for f in cat.values():
        f["allergenes_texte"] = allergenes.reperer(f["ingredients"])
    return cat, etat_final(), va


if __name__ == "__main__":
    import sys
    ctx = contexte(Path(sys.argv[1]))
    for partie, n, g in (("dev", 40, 1), ("test", 105, 2)):
        jeu = creer(partie, n, g, *ctx)
        (config.RACINE / "reports" / f"questions_{partie}.json").write_text(json.dumps(jeu, ensure_ascii=False, indent=1))
        print(partie, len(jeu), "sans réponse possible :", sum(not q["attendus"] for q in jeu))
