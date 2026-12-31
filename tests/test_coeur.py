import json

import pytest

from shop import allergenes as al, config, evenements as ev, recherche, vecteurs
from shop.agent import comprendre as cp, redaction as rd


def st(ingredients, tags=(), traces=()):
    return al.statuts(list(tags), list(traces), ingredients)


def test_sans_ingredients_on_ne_sait_pas():
    s = st(None)
    assert set(s.values()) == {"inconnu"}
    assert "ne peux pas me prononcer" in al.phrase("lait", s["lait"])


def test_ingredients_plus_forts_que_les_etiquettes():
    assert st("Sucre, _lait_ entier en poudre, NOISETTES")["lait"] == "contient"
    assert st("Sucre, _lait_ entier en poudre, NOISETTES")["fruits_a_coque"] == "contient"


@pytest.mark.parametrize("texte,cle", [("lait de coco", "lait"), ("beurre de cacao", "lait"), ("noix de muscade", "fruits_a_coque"), ("crème de marrons", "lait")])
def test_faux_amis(texte, cle):
    assert st(texte)[cle] == "non_declare"


def test_peut_contenir_donne_traces():
    s = st("Farine de blé, sucre. Peut contenir des traces de sésame et de lait.")
    assert (s["gluten"], s["sesame"], s["lait"]) == ("contient", "traces", "traces")


def test_jamais_garanti():
    assert not any("garanti" in p for p in al.PHRASES.values())


def test_exclusion_couvre_inconnu_et_traces():
    s = st("Farine de blé. Traces de lait")
    assert "lait" in al.a_exclure(s) and "gluten" in al.a_exclure(s) and "soja" not in al.a_exclure(s)
    assert len(al.a_exclure(st(None))) == 14


@pytest.mark.parametrize("m,attendu", [("mon fils est allergique aux cacahuètes", {"arachides"}), ("je suis cœliaque", {"gluten"}),
                                       ("intolérance au lactose", {"lait"}), ("je cherche du lait", set())])
def test_allergies_declarees(m, attendu):
    assert cp.allergies_declarees(m) == attendu


def test_sans_x():
    assert cp.exclusions("des biscuits sans noisettes, pas chers") == {"fruits_a_coque"}
    assert cp.exclusions("sans sucre") == set()


def demande(**k):
    return {"action": "chercher", "produit": "x", "marque": "", "prix_max": None, "allergenes": [], "labels": [], "nutriscore_max": None, "tri": "pertinence",
            "retirer": [], "numeros": [], "quantite": None, "attribut": "general", **k}


def test_prix_invente_retire():
    assert cp.completer(demande(prix_max=5), "du miel pas cher", {})["prix_max"] is None
    assert cp.completer(demande(prix_max=5), "du miel à moins de 5 euros", {})["prix_max"] == 5


def test_numero_hors_liste_retire():
    d = cp.completer(demande(action="panier_ajouter", numeros=[2, 5]), "le 5", {"affiches": [{"nom": "a"}, {"nom": "b"}]})
    assert d["numeros"] == [2]


@pytest.mark.parametrize("m,ok", [("oui", True), ("ok", True), ("je confirme", True), ("oui mais enlève le miel et change tout", False), ("ouistiti", False)])
def test_oui(m, ok):
    assert bool(cp.OUI.match(al.normaliser(m))) is ok


def test_evenements_invalides():
    for brut in (b"non", b'{"type":"prix","code":"123","prix":-1,"date":"","version":1}', b'{"type":"prix","code":"123","prix":1}'):
        e, motif = ev.valider(config.SUJET_PRIX, brut)
        assert e is None and motif
    assert ev.valider(config.SUJET_PRIX, b'{"type":"prix","code":"123","prix":1.5,"date":"2026-01-01","version":1}')[0].prix == 1.5


FICHE = {"code": "1", "nom": "Miel", "marques": ["Lune"], "labels": ["bio"], "nutriscore": "c", "allergenes": st("miel"), "categories_fr": ["Miels"]}
VIF = {"prix": 3.0, "stock": 4}


@pytest.mark.parametrize("c,v,ok", [({}, {}, True), ({"prix_max": 2.99}, {}, False), ({"prix_max": 3}, {}, True), ({"labels": ["halal"]}, {}, False), ({"nutriscore_max": "b"}, {}, False),
                                    ({"allergenes": ["lait"]}, {}, True), ({}, {"stock": 0}, False), ({}, {"prix": None}, False)])
def test_conforme(c, v, ok):
    assert recherche.conforme(FICHE, {**VIF, **v}, c) is ok


def test_alerte_du_controle_exclut():
    assert not recherche.conforme({**FICHE, "alertes": ["lait"]}, VIF, {"allergenes": ["lait"]})


def test_vecteur_independant_du_prix():
    assert vecteurs.empreinte(FICHE) == vecteurs.empreinte({**FICHE, "prix": 9})


def test_tri_par_prix():
    assert [p["prix"] for p in recherche.ordonner([{"prix": 3}, {"prix": 1}, {"prix": 2}], "prix")] == [1, 2, 3]


def test_ligne_produit():
    l = rd.ligne_produit(1, {**FICHE, **VIF, "marque": "Lune", "quantite": "250 g", "promo": True, "prix_reference": 4.0})
    assert "3,00 €" in l and "au lieu de 4,00 €" in l and "plus que 4 en stock" in l


def test_boutique_yaml():
    import yaml
    infos = yaml.safe_load((config.CONFIG / "boutique.yaml").read_text())["infos"]
    assert len({i["id"] for i in infos}) == len(infos) and all(i["questions"] and i["reponse"] for i in infos)
    json.dumps(infos)


def test_rayon_commun():
    ps = [{"categories": ["en:meals", "en:pizzas", f"en:pizza-{i}"]} for i in range(4)]
    assert recherche.rayon_commun(ps) == "en:pizzas"
    assert recherche.rayon_commun(ps[:2]) is None


def test_pluriel_en_x():
    assert st("Filets de maquereaux (51 %), eau")["poisson"] == "contient"


def test_label_ecrit_retenu():
    assert cp.completer(demande(), "jus d'orange sans sucres ajoutés", {})["labels"] == ["sans_sucres_ajoutes"]
    assert cp.completer(demande(action="preciser", retirer=["labels"]), "tant pis pour le bio", {"recherche": {"labels": ["bio"]}})["labels"] == []


def test_l_allergene_demande_est_toujours_verifie():
    memoire = {"affiches": [{"nom": "a"}], "allergies": ["soja"]}
    d = cp.completer(demande(action="question_produit", numeros=[1]), "le 1 contient des arachides ?", memoire)
    assert d["allergenes"] == ["arachides"] and d["attribut"] == "allergenes"


@pytest.mark.parametrize("message,cle,valeur", [("du riz avec un nutriscore A ou mieux", "nutriscore_max", "a"), ("du miel, 5,50 € grand max", "prix_max", 5.5),
                                                ("du riz à 2 € ou 3 €", "prix_max", None), ("quel est le nutri-score", "nutriscore_max", None)])
def test_contraintes_ecrites_jamais_perdues(message, cle, valeur):
    assert cp.completer(demande(), message, {})[cle] == valeur


def test_ingredients_affiches_sans_balises():
    assert rd.lisible('Farine de <span class="allergen">BLÉ</span>, _lait_') == "Farine de BLÉ, lait"
