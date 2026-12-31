"""Casse le flux exprès, puis vérifie que l'état final est exactement celui attendu.

Doublons, désordre, messages illisibles et arrêts brutaux (kill -9) du consommateur en plein traitement.
"""
import json
import random
import signal
import subprocess
import sys
import time

from shop import config, documents, donnees, evenements, sql, vecteurs
import jeu_recherche as jr


def etat_bases() -> tuple[dict, dict]:
    with sql.connexion() as c:
        pg = {r["code"]: (float(r["prix"]), r["quantite"]) for r in c.execute("select code,prix,quantite from prix_courant join stock_courant using(code)")}
    qd, suite = {}, None
    while True:
        pts, suite = vecteurs.client().scroll(config.COLLECTION, limit=2000, offset=suite, with_payload=["code", "prix", "stock"])
        qd.update({p.payload["code"]: (p.payload.get("prix"), p.payload.get("stock")) for p in pts})
        if suite is None:
            return pg, qd


def main(arrets: int = 6, graine: int = 7):
    r = random.Random(graine)
    fiches = [{"type": "fiche", "version": 1, **f} for f in donnees.lire("catalogue.jsonl")]
    evts = donnees.lire("evenements.jsonl")
    attendu = {c: (v["prix"], v["stock"]) for c, v in jr.etat_final().items()}
    flux = fiches + evts
    flux += r.sample(flux, len(flux) // 10)
    r.shuffle(flux)
    sql.initialiser(vider=True); documents.initialiser(vider=True); vecteurs.creer_collection(vider=True); evenements.vider_sujets()
    p = evenements.producteur()
    casses = [b'{"type":"prix","code":"123","prix":-4,"date":"2026-02-01","version":3}', b"pas du json", b'{"type":"prix","code":"9","prix":"gratuit","date":"x","version":1}']
    n_casses = len(flux) // 100
    for _ in range(n_casses):
        p.produce(config.SUJET_PRIX, key="x", value=r.choice(casses))
    evenements.publier(p, flux)
    t0, tues, avancement = time.time(), 0, []
    while True:
        proc = subprocess.Popen([sys.executable, "-c", "from shop import consommateur as c, sql, vecteurs; print('T', c.boucle(arret_si_vide=20), flush=True)"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if tues < arrets:
            try:
                proc.wait(r.uniform(16, 24))
            except subprocess.TimeoutExpired:
                proc.send_signal(signal.SIGKILL); proc.wait(); tues += 1
                avancement.append(documents.base().fiches.count_documents({}))
                continue
        sortie = proc.communicate()[0]
        break
    duree = time.time() - t0
    pg, qd = etat_bases()
    res = {"messages": len(flux) + n_casses, "doublons_ajoutes": len(flux) - len(fiches) - len(evts), "illisibles": n_casses, "arrets_brutaux": tues, "fiches_ecrites_a_chaque_arret": avancement,
           "duree_s": round(duree), "produits": len(attendu), "ecarts_postgresql": sum(pg.get(c) != v for c, v in attendu.items()),
           "ecarts_qdrant": sum(qd.get(c) != v for c, v in attendu.items()), "fiches_mongo": documents.base().fiches.count_documents({}), "points_qdrant": len(qd), "dernier_lot": sortie.strip()[-200:]}
    (config.RACINE / "reports" / "panne_flux.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
