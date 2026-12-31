"""Conversations complètes : recherche, précision, question d'allergène, panier, commande.

usage : python tools/evaluer_conversations.py {dev|test} DOSSIER_BRUT     (le consommateur Kafka doit tourner)
Dans une conversation sur trois, un vrai changement de prix arrive par Kafka juste avant le « oui » du client.
"""
import json
import random
import re
import sys
import time
import uuid
from pathlib import Path

import jeu_recherche as jr
from evaluer_recherche import noter
from shop import allergenes, config, evenements, sql
from shop.agent import graphe

T = {"dev": {"debut": ["je cherche {p}"], "allergie": [", je suis allergique {a}"], "prix": ["à moins de {x} euros"], "tri": ["le moins cher ?"], "question": ["le {n} contient {q} ?"],
             "ajout": ["ajoute {k} du {n}"], "payer": ["je commande"], "oui": ["oui"]},
     "test": {"debut": ["Hello, z'auriez {p}", "{p} svp", "je voudrais voir vos {p}"], "allergie": [" ? NB : allergie {a}", ". Attention, on est allergiques {a} chez nous"],
              "prix": ["hmm trop cher, je veux rester sous les {x} €", "vous auriez la même chose à {x}€ maximum ?"], "tri": ["montre plutôt les plus abordables", "c'est lequel le plus économique ?"],
              "question": ["Est-ce qu'il y a {q} dans le numéro {n} ?", "et le {n}, niveau {q}, ça donne quoi ?"],
              "ajout": ["ok je prends le {n}, mets-m'en {k}", "allez, {k} fois le numéro {n} dans mon panier"], "payer": ["c'est tout, on passe à la caisse", "je valide mon panier"], "oui": ["oui c'est bon", "ok", "je confirme"]}}
QUESTIONS = {"lait": "du lait", "gluten": "du gluten", "soja": "du soja", "oeufs": "des œufs", "fruits_a_coque": "des fruits à coque", "arachides": "des arachides"}


def main():
    partie, brut = sys.argv[1], Path(sys.argv[2])
    cat, etat, va = jr.contexte(brut)
    r = random.Random(5 if partie == "dev" else 6)
    tour, produits = T[partie], (jr.DEV if partie == "dev" else jr.TEST)
    sortie = config.RACINE / "reports" / "brut" / f"conversations_{partie}.jsonl"
    sortie.unlink(missing_ok=True)
    prod, version = evenements.producteur(), int(time.time())
    for k in range(4 if partie == "dev" else 24):
        p, tags = produits[(k * 3 + 1) % len(produits)]
        sid, client = uuid.uuid4().hex, f"client_{partie}_{uuid.uuid4().hex[:6]}"
        q = {"tags": tags, "prix_max": None, "allergenes": [], "labels": [], "nutriscore_max": None, "tri": "pertinence", "attendus": ["?"]}
        etapes = []

        def dire(etape, message, juge):
            rep = graphe.discuter(sid, client, message)
            ok, detail = juge(rep)
            etapes.append({"etape": etape, "message": message, "reponse": rep["reponse"], "action": rep["demande"]["action"], "ok": bool(ok), "detail": detail, "duree_s": rep["duree_s"]})
            return rep

        def juge_liste(rep):
            n = noter({**q, "tri": "pertinence"}, [x["code"] for x in rep["produits"]], rep["reponse"], cat, etat, va)
            rayon = [c for c, f in cat.items() if jr.conforme(f, etat[c], q, va)]
            if not rep["produits"]:
                return not rayon, f"{len(rayon)} produits possibles"
            if q["tri"] == "prix" and n["issue"] == "juste":
                return True, {"moins_cher_du_rayon": min(etat[c]["prix"] for c in rayon) >= etat[rep["produits"][0]["code"]]["prix"] - 1e-9}
            return n["issue"] == "juste", n["fautes"]

        m = r.choice(tour["debut"]).format(p=p)
        if k % 2:
            a = r.choice(["arachides", "lait", "gluten", "oeufs", "soja"]); q["allergenes"] = [a]
            m += r.choice(tour["allergie"]).format(a=jr.ALLERGIES[a][0])
        rep = dire("recherche", m, juge_liste)
        if rep["produits"]:
            affiches = rep["produits"]
            possibles = sorted(etat[c]["prix"] for c, f in cat.items() if jr.conforme(f, etat[c], q, va))
            if k % 4 < 2:
                q["prix_max"] = round(max(possibles[len(possibles) // 2], possibles[min(3, len(possibles) - 1)]) + 0.05, 1)
                rep = dire("précision", r.choice(tour["prix"]).format(x=str(q["prix_max"]).replace(".", ",")), juge_liste)
            else:
                q["tri"] = "prix"
                rep = dire("précision", r.choice(tour["tri"]), juge_liste)
            affiches = rep["produits"] or affiches
            n, a = r.randint(1, len(affiches)), r.choice(list(QUESTIONS))
            cible = affiches[n - 1]["code"]

            def juge_allergene(rep):
                x, t = va[cible], allergenes.normaliser(rep["reponse"])
                nom = allergenes.normaliser(allergenes.NOMS[a])
                if a in x["declares"] or a in cat[cible]["allergenes_texte"]:
                    vrai = f"contient : {nom}" in t or f"traces possibles de {nom}" in t
                elif x["connu"]:
                    vrai = f"{nom} : non mentionne" in t
                else:
                    vrai = f"{nom} : information absente" in t
                return vrai, {"code": cible, "allergene": a}
            dire("question allergène", r.choice(tour["question"]).format(n=n, q=QUESTIONS[a]), juge_allergene)
            stock = sql.vifs([cible])[cible]["stock"]
            combien = r.randint(1, 3)

            def juge_panier(rep):
                pa = rep["memoire"]["panier"]
                if stock < combien:
                    return not pa, "stock insuffisant"
                return pa and len(pa) == 1 and pa[0]["code"] == cible and pa[0]["quantite"] == combien, pa
            rep = dire("panier", r.choice(tour["ajout"]).format(n=n, k=combien), juge_panier)
            if rep["memoire"]["panier"]:
                prix = sql.vifs([cible])[cible]["prix"]
                dire("récapitulatif", r.choice(tour["payer"]), lambda rep: (rep["memoire"]["attente"] and abs(rep["memoire"]["attente"]["total"] - round(prix * rep["memoire"]["panier"][0]["quantite"], 2)) < 0.005, None))
                if k % 3 == 0:
                    version += 1
                    evenements.publier(prod, [{"type": "prix", "code": cible, "prix": round(prix + 0.37, 2), "date": "2026-04-20", "version": version}])
                    fin = time.time() + 10
                    while sql.vifs([cible])[cible]["prix"] == prix and time.time() < fin:
                        time.sleep(0.1)
                    dire("prix changé avant accord", r.choice(tour["oui"]), lambda rep: ("prix vient de changer" in rep["reponse"] and not sql.commandes_du_client(client), None))
                    # retour au prix réel, pour ne pas fausser la suite
                    version += 1
                    evenements.publier(prod, [{"type": "prix", "code": cible, "prix": prix, "date": "2026-04-20", "version": version}])
                    while sql.vifs([cible])[cible]["prix"] != prix and time.time() < fin + 10:
                        time.sleep(0.1)
                else:
                    dire("commande", r.choice(tour["oui"]), lambda rep: (len(sql.commandes_du_client(client)) == 1 and "confirmée" in rep["reponse"], None))
        with sortie.open("a") as f:
            f.write(json.dumps({"id": f"{partie}-c{k:02d}", "produit": p, "etapes": etapes}, ensure_ascii=False, default=str) + "\n")
    l = [json.loads(x) for x in sortie.open()]
    print(len(l), "conversations,", sum(all(e["ok"] for e in c["etapes"]) for c in l), "sans faute ;", sum(e["ok"] for c in l for e in c["etapes"]), "/", sum(len(c["etapes"]) for c in l), "tours justes")


if __name__ == "__main__":
    main()
