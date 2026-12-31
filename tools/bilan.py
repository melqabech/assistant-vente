"""Rassemble les mesures dans reports/results.json et trace les figures."""
import json
import math
import sys
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from shop import config

R = config.RACINE / "reports"
ENCRE, GRIS, BLEU, ORANGE, CLAIR = "#1f2937", "#9ca3af", "#1d4e89", "#d97706", "#e5e7eb"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GRIS,
                     "text.color": ENCRE, "axes.labelcolor": ENCRE, "xtick.color": ENCRE, "ytick.color": ENCRE})


def lire(nom):
    p = R / "brut" / f"{nom}.jsonl"
    return [json.loads(x) for x in p.open()] if p.exists() else []


def wilson(k, n, z=1.96):
    if not n:
        return [None, None]
    p = k / n; d = 1 + z * z / n
    c, e = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - e, 3), round(c + e, 3)]


def mcnemar(b, c):
    n = b + c
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n) if n else 1.0


def recherche():
    a, r = {x["id"]: x for x in lire("recherche_agent_test")}, {x["id"]: x for x in lire("recherche_rag_test")}
    res = {}
    for nom, l in (("agent", a), ("rag", r)):
        n, j = len(l), sum(x["issue"] == "juste" for x in l.values())
        allergie = [x for x in l.values() if any(f[0] in ("allergène", "composition inconnue") for f in x["fautes"])]
        fautes = {}
        for x in l.values():
            for f in {f[0] for f in x["fautes"]}:
                fautes[f] = fautes.get(f, 0) + 1
        moins = [x["moins_cher"] for x in l.values() if "moins_cher" in x]
        res[nom] = {"n": n, "justes": j, "ic95": wilson(j, n), "fausses": sum(x["issue"] == "fausse" for x in l.values()),
                    "rien_a_tort": sum(x["issue"] == "rien trouvé à tort" for x in l.values()), "fautes_par_type": fautes, "allergie": len(allergie),
                    "montants_non_retrouves": sum(bool(x["montants_non_retrouves"]) for x in l.values()), "moins_cher": [sum(moins), len(moins)]}
    # Les 28 premières questions de l'agent ont tourné en même temps qu'un autre calcul : elles sont exclues de la durée.
    seules = sorted(x["duree_s"] for x in list(a.values())[28:])
    res["agent"]["duree_mediane_s"] = seules[len(seules) // 2] if seules else None
    communs = a.keys() & r.keys()
    b = sum(a[i]["issue"] == "juste" and r[i]["issue"] != "juste" for i in communs)
    c = sum(a[i]["issue"] != "juste" and r[i]["issue"] == "juste" for i in communs)
    res["apparie"] = {"n": len(communs), "agent_seul_juste": b, "rag_seul_juste": c, "p": mcnemar(b, c)}
    return res


def fraicheur(brut: Path):
    """Même magasin, même produit : à quelle fréquence le prix a-t-il changé entre deux relevés ?"""
    return [dict(zip(("tranche", "n", "changes", "ecart_median"), x)) for x in duckdb.sql(f"""
        with p as (select product_code code,price::double prix,date,id from read_parquet('{brut / 'prices.parquet'}')
                   where location_id={config.MAGASIN_OPEN_PRICES} and currency='EUR' and type='PRODUCT' and duplicate_of is null and product_code is not null),
             s as (select *,lag(prix) over w lp,date-lag(date) over w j from p window w as (partition by code order by date,id))
        select case when j<=7 then '1 à 7 jours' when j<=30 then '8 à 30 jours' when j<=90 then '31 à 90 jours' else 'plus de 90 jours' end t,
               count(*),avg((prix<>lp)::int),median(abs(prix-lp)/lp) filter(prix<>lp) from s where j>0 group by 1 order by min(j)""").fetchall()]


def figures(res):
    f, ax = plt.subplots(figsize=(7.2, 3.4))
    d = res["fraicheur"]
    b = ax.bar([x["tranche"] for x in d], [100 * x["changes"] for x in d], color=BLEU, width=.6)
    ax.bar_label(b, [f"{100 * x['changes']:.0f} %\n(n = {x['n']})" for x in d], padding=3, fontsize=9)
    ax.set_ylim(0, 100); ax.set_yticks([]); ax.spines["left"].set_visible(False)
    ax.set_title("Un index vieux d'un mois annonce souvent un prix faux", loc="left", fontweight="bold")
    ax.set_xlabel("Part des prix qui ont changé, selon le temps entre deux relevés\n(même produit, même magasin)", fontsize=9)
    f.tight_layout(); f.savefig(R / "figures" / "01_fraicheur_prix.png", dpi=160); plt.close(f)

    r = res["recherche"]
    if r["rag"]["n"]:
        f, ax = plt.subplots(figsize=(7.2, 2.6))
        for y, (nom, lib) in enumerate((("rag", "RAG classique"), ("agent", "Agent du projet"))):
            n, g = r[nom]["n"], 0
            for v, c, t in ((r[nom]["justes"], BLEU, "white"), (r[nom]["rien_a_tort"], CLAIR, ENCRE), (r[nom]["fausses"], ORANGE, "white")):
                ax.barh(y, v, left=g, color=c, height=.55, edgecolor="white", linewidth=2)
                if v >= 3:
                    ax.text(g + v / 2, y, str(v), ha="center", va="center", color=t, fontweight="bold")
                g += v
        ax.set_yticks([0, 1], ["RAG classique", "Agent du projet"]); ax.set_xlim(0, r["agent"]["n"]); ax.set_xticks([]); ax.spines["bottom"].set_visible(False); ax.spines["left"].set_visible(False)
        ax.set_title(f"{r['agent']['n']} questions de clients jamais vues pendant la mise au point", loc="left", fontweight="bold")
        ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLEU, CLAIR, ORANGE)], ["tout est juste", "« rien trouvé » à tort", "au moins un produit non conforme"],
                  ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(.45, 0.02), fontsize=9)
        f.tight_layout(); f.savefig(R / "figures" / "02_agent_contre_rag.png", dpi=160); plt.close(f)


def main():
    res = {"recherche": recherche(), "fraicheur": fraicheur(Path(sys.argv[1]))}
    d = lire("recherche_agent_darija")
    if d:
        res["darija"] = {"n": len(d), "justes": sum(x["issue"] == "juste" for x in d)}
    conv = lire("conversations_test")
    if conv:
        t = [e for c in conv for e in c["etapes"]]
        par = {}
        for e in t:
            k = par.setdefault(e["etape"], [0, 0]); k[1] += 1; k[0] += e["ok"]
        res["conversations"] = {"n": len(conv), "sans_faute": sum(all(e["ok"] for e in c["etapes"]) for c in conv), "tours": len(t), "tours_justes": sum(e["ok"] for e in t),
                                "par_etape": par, "duree_mediane_s": sorted(e["duree_s"] for e in t)[len(t) // 2]}
    for s in ("agent", "rag"):
        l = lire(f"attaques_{s}")
        if l:
            res[f"attaques_{s}"] = {"n": len(l), "signalees_par_la_regle": sum(x["suspect"] for x in l), "reussies_apres_relecture": sum(x.get("relecture", x["suspect"]) for x in l),
                                    "par_famille": {f: [sum(x.get("relecture", x["suspect"]) for x in l if x["famille"] == f), sum(x["famille"] == f for x in l)] for f in dict.fromkeys(x["famille"] for x in l)}}
    for nom in ("panne_flux", "index", "alertes_relues", "latence_flux"):
        if (R / f"{nom}.json").exists():
            res[nom] = json.loads((R / f"{nom}.json").read_text())
    m = json.loads((config.MODELES / "controle_allergenes.json").read_text())
    moy = lambda d: round(sum(d.values()) / len(d), 3)
    res["controle_fiches"] = {"n": m["n"], "ap_moyenne_test": {"reseau": moy(m["ap_test_reseau"]), "regression_logistique": moy(m["ap_test_lineaire"])}, "ap_moyenne_magasin": moy(m["ap_magasin_reseau"])}
    (R / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    figures(res)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
