"""Agent LangGraph : comprendre, agir avec un outil, rédiger. Un seul outil par message."""
import time
import uuid

from langgraph.graph import END, START, StateGraph

from .. import allergenes, documents, recherche, sql
from . import boutique, comprendre as cp, llm, redaction as rd, trier
from .etat import CRITERES_VIDES, VIDE, Etat


def n_comprendre(e: Etat) -> dict:
    mem, msg = e["memoire"], allergenes.normaliser(e["message"])
    # Un « oui » ne vaut accord que juste après un récapitulatif chiffré.
    if mem["attente"]:
        if cp.OUI.match(msg):
            return {"demande": {"action": "confirmer"}, "trace": ["confirmation"]}
        if cp.NON.match(msg):
            return {"demande": {"action": "annuler"}, "trace": ["annulation"]}
    try:
        d = cp.comprendre(e["message"], mem)
        trace = ["modele"]
    except llm.ErreurLLM:
        d = cp.completer({**{k: ([] if isinstance(v, list) else v) for k, v in CRITERES_VIDES.items()}, "produit": e["message"][:60],
                          "action": "chercher", "retirer": [], "numeros": [], "quantite": None, "attribut": "general"}, e["message"], mem)
        trace = ["secours"]
    mem = {**mem, "allergies": sorted(set(mem["allergies"]) | set(d["allergies_declarees"])), "attente": None}
    return {"demande": d, "memoire": mem, "trace": trace}


def n_chercher(e: Etat) -> dict:
    d, mem = e["demande"], dict(e["memoire"])
    if d["action"] == "preciser":
        c = {**CRITERES_VIDES, **mem["recherche"], **{k: CRITERES_VIDES[k] for k in d["retirer"]}}
        for k in ("produit", "marque", "prix_max", "nutriscore_max"):
            if d[k]:
                c[k] = d[k]
        if d["tri"] != "pertinence":
            c["tri"] = d["tri"]
        c["labels"] = sorted(set(c["labels"]) | set(d["labels"]))
        c["allergenes"] = sorted(set(c["allergenes"]) | set(d["allergenes"]))
    else:
        c = {k: d[k] for k in CRITERES_VIDES}
    # Une allergie déclarée vaut pour toute la conversation, quoi que comprenne le modèle ensuite.
    c["allergenes"] = sorted(set(c["allergenes"]) | set(mem["allergies"]))
    if not (c["produit"] or c["marque"]):
        return {"reponse": "Quel produit cherchez-vous ?", "memoire": mem}
    trouves, trace = recherche.trouver(c), e["trace"]
    try:
        produits = trier.pertinents(c["produit"], trouves) if c["produit"] else trouves
        trace = trace + ["tri"]
        rayon = recherche.rayon_commun(produits) if c["tri"] != "pertinence" else None
        if rayon:
            tete = recherche.tout_le_rayon(rayon, c)[:10]
            produits = trier.pertinents(c["produit"], tete) or produits if c["produit"] else tete
            trace = trace + [f"rayon {rayon}"]
    except llm.ErreurLLM:
        produits = trouves[:3]
        trace = trace + ["secours"]
    produits = recherche.ordonner(produits, c["tri"])[:3]
    mem["recherche"] = c
    if not produits:
        crit = [x for x in [f"moins de {rd.euros(c['prix_max'])}" if c["prix_max"] else "",
                            "sans " + ", ".join(allergenes.NOMS[a] for a in c["allergenes"]) if c["allergenes"] else "",
                            ", ".join(c["labels"]).replace("_", " "), f"Nutri-Score {c['nutriscore_max'].upper()} ou mieux" if c["nutriscore_max"] else "",
                            f"marque {c['marque']}" if c["marque"] else ""] if x]
        return {"memoire": mem, "produits": [], "trace": trace, "reponse":
                f"Je n'ai pas de produit « {c['produit'] or c['marque']} » en stock" + (f" avec ces critères ({' ; '.join(crit)})" if crit else "")
                + ". Voulez-vous élargir la recherche ?"}
    mem["affiches"] = [{"code": p["code"], "nom": p["nom"]} for p in produits]
    entete = {"prix": "Du moins cher au plus cher :", "nutriscore": "Du meilleur Nutri-Score au moins bon :",
              "proteines": "Du plus riche en protéines au moins riche :", "sucre": "Du moins sucré au plus sucré :"}.get(c["tri"], "Voici ce que je vous propose :")
    if "secours" in trace:
        entete = "Je n'ai pas pu analyser votre demande en détail. Voici de simples résultats de recherche : vérifiez qu'ils correspondent à vos critères."
    lignes = [rd.ligne_produit(i, p) for i, p in enumerate(produits, 1)]
    rep = "\n".join([entete] + lignes + (["", rd.avertissement(c["allergenes"])] if c["allergenes"] else []))
    return {"reponse": rep, "memoire": mem, "produits": produits, "faits": [rd.fait(p) for p in produits], "trace": trace}


def _cibles(e: Etat) -> list[dict]:
    aff = e["memoire"]["affiches"]
    nums = e["demande"]["numeros"] or ([1] if len(aff) == 1 else [])
    codes = [aff[i - 1]["code"] for i in nums]
    fiches, vifs = documents.fiches(codes), sql.vifs(codes)
    return [{**fiches[c], **vifs[c]} for c in codes if c in fiches]


def n_question(e: Etat) -> dict:
    d, ps = e["demande"], _cibles(e)
    if not ps:
        return {"reponse": "De quel produit parlez-vous ? Donnez-moi son numéro dans la liste." if e["memoire"]["affiches"] else "Quel produit cherchez-vous ?"}
    blocs = []
    for p in ps:
        l = [f"**{p['nom']}**" + (f" ({p['marque']})" if p.get("marque") else "")]
        a = d["attribut"]
        demandes = sorted(set(d["allergenes"]) | set(e["memoire"]["allergies"]))
        if a in ("prix", "general"):
            l.append(f"Prix : {rd.euros(p['prix'])}" + (" (promotion)" if p["promo"] else ""))
        if a in ("stock", "general"):
            l.append("En stock" if p["stock"] > 5 else f"Plus que {p['stock']} en stock" if p["stock"] else "En rupture de stock")
        if a == "allergenes" or demandes:
            st = p["allergenes"]
            vus = demandes or [k for k, s in st.items() if s in ("contient", "traces")]
            if vus:
                l += [allergenes.phrase(k, st[k]).capitalize() + "." for k in vus]
                l += [f"Attention : ce type de produit contient souvent {allergenes.NOMS[k]}, la fiche est peut-être incomplète."
                      for k in vus if k in p.get("alertes", [])]
            else:
                l.append("Fiche sans liste d'ingrédients : je ne peux pas me prononcer sur les allergènes." if "inconnu" in st.values()
                         else "Aucun des 14 allergènes réglementés n'est mentionné dans la liste d'ingrédients. Vérifiez l'emballage.")
        if a == "ingredients":
            l.append(f"Ingrédients : {rd.lisible(p['ingredients'])[:600]}" if p["ingredients"] else "La liste d'ingrédients n'est pas renseignée.")
        if a == "nutrition":
            n = p.get("nutrition_100g", {})
            noms = {"energy-kcal": "kcal", "sugars": "g de sucres", "proteins": "g de protéines", "fat": "g de matières grasses", "salt": "g de sel"}
            l.append("Pour 100 g : " + ", ".join(f"{str(n[k]).replace('.', ',')} {v}" for k, v in noms.items() if k in n) if n else "Valeurs nutritionnelles non renseignées.")
            if p.get("nutriscore"):
                l.append(f"Nutri-Score {p['nutriscore'].upper()}")
        blocs.append("\n".join(l))
    return {"reponse": "\n\n".join(blocs), "produits": ps, "faits": [rd.fait(p) for p in ps]}


def _recap(panier: list[dict]) -> tuple[str, float]:
    vifs = sql.vifs([l["code"] for l in panier])
    total, lignes = 0.0, []
    for l in panier:
        v = vifs[l["code"]]
        total += v["prix"] * l["quantite"]
        lignes.append(f"- {l['quantite']} x {l['nom']} : {rd.euros(v['prix'] * l['quantite'])}")
    total = round(total, 2)
    return "\n".join(lignes) + f"\nTotal : {rd.euros(total)}", total


def n_panier(e: Etat) -> dict:
    d, mem = e["demande"], dict(e["memoire"])
    panier = [dict(l) for l in mem["panier"]]
    if d["action"] == "panier_voir" and not panier:
        return {"reponse": "Votre panier est vide."}
    if d["action"] == "panier_retirer":
        mot = allergenes.normaliser(d["produit"])
        codes = {p["code"] for p in _cibles(e)}
        reste = [l for l in panier if l["code"] not in codes and not (mot and mot in allergenes.normaliser(l["nom"]))]
        if len(reste) == len(panier) and len(panier) != 1:
            return {"reponse": "Quel article voulez-vous retirer ?"}
        panier = reste if len(reste) < len(panier) else []
    notes = []
    if d["action"] == "panier_ajouter":
        ps = _cibles(e)
        if not ps:
            return {"reponse": "Quel produit voulez-vous ajouter ? Donnez-moi son numéro dans la liste."}
        for p in ps:
            deja = next((l for l in panier if l["code"] == p["code"]), None)
            q = d["quantite"] + (deja["quantite"] if deja else 0)
            if p["stock"] < q:
                notes.append(f"{p['nom']} : il n'en reste que {p['stock']}, je ne l'ai pas ajouté." if p["stock"] else f"{p['nom']} est en rupture.")
                continue
            mauvais = [a for a in mem["allergies"] if p["allergenes"][a] != "non_declare"]
            if mauvais:
                notes.append("Attention, " + " ; ".join(allergenes.phrase(a, p["allergenes"][a]) for a in mauvais) + ". Je ne l'ai pas ajouté.")
                continue
            if deja:
                deja["quantite"] = q
            else:
                panier.append({"code": p["code"], "nom": p["nom"], "quantite": q})
    mem["panier"] = panier
    texte = ("Votre panier :\n" + _recap(panier)[0]) if panier else "Votre panier est vide."
    return {"reponse": "\n".join(notes + [texte]), "memoire": mem}


def n_commander(e: Etat) -> dict:
    mem = dict(e["memoire"])
    if not mem["panier"]:
        return {"reponse": "Votre panier est vide : ajoutez d'abord un produit."}
    texte, total = _recap(mem["panier"])
    mem["attente"] = {"total": total, "cle": str(uuid.uuid4())}
    return {"reponse": f"Récapitulatif :\n{texte}\nConfirmez-vous la commande ? (oui / non)", "memoire": mem}


def n_confirmer(e: Etat) -> dict:
    mem = dict(e["memoire"])
    att = mem["attente"]
    if e["demande"]["action"] == "annuler":
        mem["attente"] = None
        return {"reponse": "D'accord, rien n'est commandé. Votre panier est conservé.", "memoire": mem}
    try:
        cmd = sql.passer_commande(e["client_id"], mem["panier"], att["total"], att["cle"])
    except sql.PrixModifie:
        texte, total = _recap(mem["panier"])
        mem["attente"] = {"total": total, "cle": str(uuid.uuid4())}
        return {"reponse": f"Un prix vient de changer. Nouveau récapitulatif :\n{texte}\nConfirmez-vous ? (oui / non)", "memoire": mem}
    except sql.StockInsuffisant as x:
        mem["attente"] = None
        return {"reponse": f"Le stock de « {x} » ne suffit plus. Rien n'est commandé : modifiez votre panier.", "memoire": mem}
    mem.update(panier=[], attente=None)
    return {"reponse": f"Commande n° {cmd['id']} confirmée, total {rd.euros(cmd['total'])}. Merci !", "memoire": mem}


def n_suivi(e: Etat) -> dict:
    cs = sql.commandes_du_client(e["client_id"])
    if not cs:
        return {"reponse": "Je ne trouve pas de commande associée à votre compte."}
    return {"reponse": "Vos dernières commandes :\n" + "\n".join(
        f"- n° {c['id']} du {c['date']} : {c['articles']} article(s), {rd.euros(c['total'])}, {c['statut']}" for c in cs)}


def n_boutique(e: Etat) -> dict:
    i = boutique.repondre(e["message"])
    return {"reponse": i["reponse"] if i else "Je n'ai pas cette information. Le service client pourra vous répondre depuis la rubrique « Contact »."}


def n_autre(e: Etat) -> dict:
    return {"reponse": "Bonjour ! Je peux vous aider à trouver un produit, remplir votre panier ou suivre une commande. Que cherchez-vous ?"}


ROUTES = {"chercher": "chercher", "preciser": "chercher", "question_produit": "question", "panier_ajouter": "panier",
          "panier_retirer": "panier", "panier_voir": "panier", "commander": "commander", "confirmer": "confirmer", "annuler": "confirmer",
          "suivi_commande": "suivi", "info_boutique": "boutique", "autre": "autre"}
NOEUDS = {"chercher": n_chercher, "question": n_question, "panier": n_panier, "commander": n_commander,
          "confirmer": n_confirmer, "suivi": n_suivi, "boutique": n_boutique, "autre": n_autre}


def construire():
    g = StateGraph(Etat)
    g.add_node("comprendre", n_comprendre)
    for nom, f in NOEUDS.items():
        g.add_node(nom, f)
        g.add_edge(nom, END)
    g.add_edge(START, "comprendre")
    g.add_conditional_edges("comprendre", lambda e: ROUTES[e["demande"]["action"]], {n: n for n in NOEUDS})
    return g.compile()


AGENT = construire()


def discuter(sid: str, client_id: str, message: str) -> dict:
    """Un tour de conversation, mémorisé dans MongoDB."""
    t = time.perf_counter()
    mem = documents.lire_session(f"{client_id}:{sid}") or VIDE
    s = AGENT.invoke({"message": message, "client_id": client_id, "memoire": {**VIDE, **mem}, "trace": []})
    duree = round(time.perf_counter() - t, 2)
    tour = {"message": message, "reponse": s["reponse"], "demande": s["demande"], "faits": s.get("faits", []), "trace": s["trace"], "duree_s": duree}
    documents.ecrire_session(f"{client_id}:{sid}", client_id, s["memoire"], tour)
    return {**tour, "memoire": s["memoire"], "produits": s.get("produits", [])}
