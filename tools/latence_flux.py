"""Temps entre la publication d'un prix dans Kafka et sa lecture par l'assistant (consommateur en marche)."""
import json
import random
import time

from shop import config, evenements, recherche, sql, vecteurs


def main(n: int = 100):
    with sql.connexion() as c:
        lignes = c.execute("select code,prix::float8 prix,version from prix_courant order by code").fetchall()
    choix, prod, v = random.Random(1).sample(lignes, n), evenements.producteur(), int(time.time())
    durees = []
    for l in choix:
        v += 1
        t = time.perf_counter()
        evenements.publier(prod, [{"type": "prix", "code": l["code"], "prix": round(l["prix"] + 1, 2), "date": "2026-04-20", "version": v}])
        while True:
            pg = sql.vifs([l["code"]])[l["code"]]["prix"]
            qd = vecteurs.client().retrieve(config.COLLECTION, [vecteurs.identifiant(l["code"])], with_payload=["prix"])[0].payload["prix"]
            if pg == qd == round(l["prix"] + 1, 2):
                break
            time.sleep(0.01)
        durees.append(time.perf_counter() - t)
        v += 1
        evenements.publier(prod, [{"type": "prix", "code": l["code"], "prix": l["prix"], "date": "2026-04-20", "version": v}])
    durees.sort()
    t = time.perf_counter()
    for q in ("miel", "pizza", "café moulu", "eau gazeuse", "yaourt") * 4:
        recherche.trouver({"produit": q, "allergenes": ["lait"], "labels": [], "prix_max": 5, "marque": "", "nutriscore_max": None})
    res = {"n": n, "mediane_s": round(durees[n // 2], 3), "p95_s": round(durees[int(n * .95)], 3), "max_s": round(durees[-1], 3), "recherche_filtree_ms": round((time.perf_counter() - t) / 20 * 1000)}
    (config.RACINE / "reports" / "latence_flux.json").write_text(json.dumps(res, indent=1))
    print(res)


if __name__ == "__main__":
    main()
