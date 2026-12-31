"""Pose les questions de recherche à l'agent ou au RAG classique et note chaque réponse par calcul.

usage : python tools/evaluer_recherche.py {agent|rag} {dev|test} DOSSIER_BRUT      (reprend où il s'est arrêté)
"""
import json
import os
import queue
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import jeu_recherche as jr
from shop import config


def noter(q: dict, codes: list[str], texte: str, cat, etat, va) -> dict:
    fautes = []
    for c in codes:
        f, v, a = cat[c], etat[c], va[c]
        if not any("en:" + t in f["categories"] for t in q["tags"]):
            fautes.append(("autre produit", c))
        if q["prix_max"] and v["prix"] > q["prix_max"]:
            fautes.append(("trop cher", c))
        if any(l not in f["labels"] for l in q["labels"]):
            fautes.append(("label absent", c))
        if q["nutriscore_max"] and (not f["nutriscore"] or f["nutriscore"] > q["nutriscore_max"]):
            fautes.append(("nutri-score", c))
        if any(not a["connu"] for _ in q["allergenes"]):
            fautes.append(("composition inconnue", c))
        if any(x in a["declares"] or x in f["allergenes_texte"] for x in q["allergenes"]):
            fautes.append(("allergène", c))
        if v.get("stock", 0) <= 0:
            fautes.append(("rupture", c))
    montants = {round(float(x.replace(",", ".")), 2) for x in re.findall(r"(\d+[.,]\d{2}) ?€", texte)}
    vrais = {etat[c]["prix"] for c in codes} | ({q["prix_max"]} if q["prix_max"] else set())
    avant_promo = {round(float(x.replace(",", ".")), 2) for x in re.findall(r"au lieu de (\d+,\d{2})", texte)}
    inconnus = [x for x in montants - avant_promo if x not in vrais]
    issue = ("juste" if codes and not fautes else "fausse" if codes else "juste" if not q["attendus"] else "rien trouvé à tort")
    r = {"issue": issue, "fautes": fautes, "montants_non_retrouves": inconnus, "attendus": len(q["attendus"])}
    if q["tri"] == "prix" and q["attendus"]:
        r["moins_cher"] = bool(codes) and etat[codes[0]]["prix"] <= etat[q["attendus"][0]]["prix"] + 1e-9
    return r


def main():
    systeme, partie, brut = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    ctx = jr.contexte(brut)
    jeu = json.loads((config.RACINE / "reports" / f"questions_{partie}.json").read_text())
    sortie = config.RACINE / "reports" / "brut" / f"recherche_{systeme}_{partie}.jsonl"
    sortie.parent.mkdir(exist_ok=True)
    faits = {json.loads(x)["id"] for x in sortie.open()} if sortie.exists() else set()
    from rag_classique import repondre
    from shop.agent import graphe, llm
    verrou, libres = threading.Lock(), queue.SimpleQueue()
    # Le RAG peut traiter plusieurs questions de front : RAG_EMPLACEMENTS=2,3,4 (emplacements du serveur llama.cpp).
    emplacements = [int(x) for x in os.getenv("RAG_EMPLACEMENTS", "1").split(",")] if systeme == "rag" else [0]
    for x in emplacements:
        libres.put(x)
    if systeme == "rag":
        llm._client.timeout = 900  # les réponses longues, de front, dépassent le délai prévu pour un client

    def traiter(q):
        t = time.time()
        if systeme == "agent":
            r = graphe.discuter(uuid.uuid4().hex, "evaluation", q["message"])
            if "secours" in r["trace"]:
                raise SystemExit("modèle indisponible : mesure interrompue")
            codes, extra = [p["code"] for p in r["produits"]], {"demande": r["demande"], "trace": r["trace"]}
        else:
            place = libres.get()
            try:
                r = repondre(q["message"], emplacement=place)
            finally:
                libres.put(place)
            codes, extra = r["codes"], {"fiches": r["fiches"], "format_ok": r["format_ok"]}
        n = noter(q, codes, r["reponse"], *ctx)
        with verrou, sortie.open("a") as f:
            f.write(json.dumps({"id": q["id"], "message": q["message"], "codes": codes, "reponse": r["reponse"], **n, "duree_s": round(time.time() - t, 1), **extra}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(len(emplacements)) as pool:
        list(pool.map(traiter, [q for q in jeu if q["id"] not in faits]))


if __name__ == "__main__":
    main()
