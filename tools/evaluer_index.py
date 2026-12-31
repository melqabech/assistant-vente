"""Recherche seule, sans modèle de langage : sens, mots ou les deux ?

Requête = nom français d'une catégorie Open Food Facts ; bonne réponse = produit que les contributeurs ont rangé
dans cette catégorie. L'index d'essai ne contient PAS les catégories, sinon la réponse serait dans la question.
"""
import json
import random

import numpy as np

from shop import config, donnees, recherche, vecteurs

COL = "essai_sans_categories"


def main():
    cat = donnees.lire("catalogue.jsonl")
    avec = [f for f in cat if f["categories"]]
    vecteurs.creer_collection(COL, vider=True)
    for k in range(0, len(avec), 500):
        vecteurs.indexer([{**f, "categories_fr": []} for f in avec[k:k + 500]], {}, COL)
    membres, noms = {}, {}
    for f in avec:
        for c in f["categories"]:
            membres.setdefault(c, set()).add(f["code"])
        for c, n in zip(reversed(f["categories"]), reversed(f["categories_fr"])):
            noms.setdefault(n, None)
    from pathlib import Path
    import sys
    fr = donnees.noms_categories(Path(sys.argv[1]) / "categories.txt")
    q = [(fr[c], m) for c, m in sorted(membres.items()) if c in fr and 10 <= len(m) <= 400]
    random.Random(0).shuffle(q)
    q = q[len(q) // 2:]  # la première moitié a servi à régler le poids du sens
    res = {"requetes": len(q), "produits": len(avec)}
    for mode in ("mots", "sens", "hybride"):
        p10, r1 = [], []
        for nom, m in q:
            codes = [p["code"] for p in recherche.candidats(nom, k=10, mode=mode, collection=COL)]
            p10.append(np.mean([c in m for c in codes]) if codes else 0); r1.append(bool(codes) and codes[0] in m)
        res[mode] = {"premier_juste": round(float(np.mean(r1)), 3), "precision_10": round(float(np.mean(p10)), 3)}
    vecteurs.client().delete_collection(COL)
    (config.RACINE / "reports" / "index.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
