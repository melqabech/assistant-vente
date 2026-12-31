"""Petit jeu de 20 questions en darija écrite en lettres latines (arabizi), pour mesurer la robustesse.

Aucune mise au point n'a été faite pour la darija. Phrases à faire relire par un locuteur natif.
"""
import json
import sys
from pathlib import Path

import jeu_recherche as jr
from shop import config

Q = [
    ("salam, bghit atay khder", ["green-teas"], {}), ("wach 3andkom zitoun b a9al mn 3 euro ?", ["olives"], {"prix_max": 3}),
    ("bghit chi 3sel", ["honeys"], {}), ("khassni lhlib 3afak", ["milks"], {}), ("wach kayn sardin f l7okka ?", ["sardines", "canned-sardines"], {}),
    ("3tini chi camembert", ["camemberts"], {}), ("bghit lma dial lgaz, li rkhis", ["carbonated-waters", "carbonated-mineral-waters"], {"tri": "prix"}),
    ("wach 3andkom spaghetti bio ?", ["spaghetti"], {"labels": ["bio"]}), ("bghit chocolat b lhlib, weldi 3ando allergie dial cacahuete", ["milk-chocolates", "chocolates"], {"allergenes": ["arachides"]}),
    ("chi khobz dial toast 3afak", ["sliced-breads"], {}), ("bghit mayonnaise a9al mn 2 euro", ["mayonnaises"], {"prix_max": 2}),
    ("wach kayn jambon halal ?", ["hams", "poultry-hams"], {"labels": ["halal"]}), ("khassni la moutarde", ["mustards"], {}),
    ("bghit batata frite surgelée", ["frozen-fried-potatoes", "frozen-potato-fries"], {}), ("3tini yaourt bla sokkar", ["yogurts"], {}),
    ("wach 3andkom lgambri ?", ["shrimps"], {}), ("bghit chi compote dial teffah l wlidati", ["apple-compotes"], {}),
    ("chi 3asir limoun mezyan", ["orange-juices"], {}), ("bghit ton f la boite b a9al mn 2 euro", ["canned-tunas", "tunas"], {"prix_max": 2}),
    ("wach kaynin lentilles f l7okka ?", ["lentils"], {}),
]

if __name__ == "__main__":
    cat, etat, va = jr.contexte(Path(sys.argv[1]))
    jeu = []
    for i, (m, tags, k) in enumerate(Q):
        q = {"produit": m, "tags": tags, "prix_max": None, "allergenes": [], "labels": [], "nutriscore_max": None, "tri": "pertinence", **k, "message": m, "id": f"darija-{i:02d}"}
        q["attendus"] = sorted((c for c, f in cat.items() if jr.conforme(f, etat[c], q, va)), key=lambda c: etat[c]["prix"])
        jeu.append(q)
    print([len(q["attendus"]) for q in jeu])
    (config.RACINE / "reports" / "questions_darija.json").write_text(json.dumps(jeu, ensure_ascii=False, indent=1))
