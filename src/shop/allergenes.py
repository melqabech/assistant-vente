"""Allergènes : de la fiche brute à un statut que l'on peut dire à un client.

Quatre statuts, et jamais « garanti sans » :
  contient     l'allergène est déclaré, ou écrit dans la liste d'ingrédients
  traces       présence possible déclarée
  non_declare  la liste d'ingrédients est connue et ne le mentionne pas
  inconnu      pas de liste d'ingrédients : on ne sait pas
"""
import re
import unicodedata

# Les 14 allergènes à déclaration obligatoire (règlement UE 1169/2011, annexe II).
NOMS = {
    "gluten": "gluten", "crustaces": "crustacés", "oeufs": "œufs", "poisson": "poisson",
    "arachides": "arachides", "soja": "soja", "lait": "lait", "fruits_a_coque": "fruits à coque",
    "celeri": "céleri", "moutarde": "moutarde", "sesame": "sésame", "sulfites": "sulfites",
    "lupin": "lupin", "mollusques": "mollusques",
}
ETIQUETTES = {
    "en:gluten": "gluten", "en:cereals-with-gluten": "gluten", "en:crustaceans": "crustaces",
    "en:eggs": "oeufs", "en:fish": "poisson", "en:peanuts": "arachides", "en:soybeans": "soja",
    "en:milk": "lait", "en:nuts": "fruits_a_coque", "en:celery": "celeri", "en:mustard": "moutarde",
    "en:sesame-seeds": "sesame", "en:sulphur-dioxide-and-sulphites": "sulfites",
    "en:lupin": "lupin", "en:molluscs": "mollusques",
    # saisies libres rencontrées dans Open Food Facts
    "en:lait": "lait", "fr:lait": "lait", "fr:avoine": "gluten", "fr:ble": "gluten", "en:ble": "gluten",
    "fr:oeufs": "oeufs", "fr:soja": "soja", "fr:amandes": "fruits_a_coque", "fr:noisettes": "fruits_a_coque",
}
# Ingrédients qui trahissent un allergène même s'il n'est pas étiqueté.
MOTIFS = {
    "gluten": r"\b(ble|froment|seigle|orge|epeautre|avoine|gluten|semoule de ble|kamut|triticale|boulgour)[sx]?\b",
    "crustaces": r"\b(crevette|crabe|homard|langoustine|crustace|ecrevisse|surimi de crabe|gambas)[sx]?\b",
    "oeufs": r"\b(oeuf|euf|ceuf|albumine d.oeuf|jaune d.oeuf|blanc d.oeuf|ovoproduit)[sx]?\b",
    "poisson": r"\b(poisson|saumon|thon|cabillaud|colin|anchois|sardine|maquereau|merlu|hareng|truite|hoki|lieu noir|morue|eglefin|dorade|daurade|fletan|lotte|tilapia|pangasius|roussette|haddock)[sx]?\b",
    "arachides": r"\b(arachide|cacahuete|cacahouete)[sx]?\b",
    "soja": r"\b(soja|soya)\b",
    "lait": r"\b(lait|lactose|lactoserum|beurre|creme|fromage|babeurre|caseine|caseinate|emmental|mozzarella|mascarpone|cheddar|yaourt|parmesan|petit-lait|faisselle|raclette|gruyere|comte|roquefort|chevre frais|ricotta|feta)[sx]?\b",
    "fruits_a_coque": r"\b(noisette|amande|noix de cajou|cajou|pistache|noix de pecan|pecan|macadamia|noix du bresil|cerneaux? de noix|noix|fruits? a coques?)[sx]?\b",
    "celeri": r"\b(celeri)[sx]?\b",
    "moutarde": r"\b(moutarde)[sx]?\b",
    "sesame": r"\b(sesame)[sx]?\b",
    "sulfites": r"\b(sulfite|metabisulfite|disulfite|anhydride sulfureux|e22[0-8])[sx]?\b",
    "lupin": r"\b(lupin)[sx]?\b",
    "mollusques": r"\b(mollusque|moule|calamar|calmar|poulpe|seiche|huitre|escargot|petoncle|encornet|saint-jacques)[sx]?\b",
}
# Expressions qui contiennent le mot sans contenir l'allergène.
FAUX_AMIS = {
    "lait": r"(laits? (de|d.) ?(coco|amandes?|avoine|soja|riz|noisettes?)|beurres? de (cacao|karite|cacahuetes?)|cremes? de (tartre|coco|marrons?|cassis|riz)|sans (lait|lactose))",
    "fruits_a_coque": r"(noix de (muscade|coco|saint-jacques|st-jacques|jambon|veau|porc)|noix muscade)",
    "gluten": r"(ble noir|sans gluten)",
    "crustaces": r"$^", "poisson": r"$^",
}
AMBIGUS = r"(peut contenir|peuvent contenir|traces? (eventuelles? )?(de|d.)|presence (eventuelle|possible)|fabrique dans un atelier|susceptible)"


def normaliser(texte: str) -> str:
    texte = (texte or "").replace("œ", "oe").replace("Œ", "oe").replace("’", "'")
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    texte = re.sub(r"<[^>]+>", "", texte)
    return re.sub(r"[_*]", "", texte)


def reperer(texte: str) -> set[str]:
    """Allergènes cités dans un texte libre (ingrédients ou message d'un client)."""
    t = normaliser(texte)
    trouves = set()
    for cle, motif in MOTIFS.items():
        propre = re.sub(FAUX_AMIS[cle], " ", t) if cle in FAUX_AMIS else t
        if re.search(motif, propre):
            trouves.add(cle)
    return trouves


def statuts(allergens_tags, traces_tags, ingredients: str | None) -> dict[str, str]:
    """Statut des 14 allergènes pour une fiche Open Food Facts."""
    tags = {str(t).lower() for t in (allergens_tags if allergens_tags is not None else [])}
    contient = {ETIQUETTES[t] for t in tags if t in ETIQUETTES}
    traces = {ETIQUETTES[t] for t in map(str.lower, traces_tags if traces_tags is not None else []) if t in ETIQUETTES}
    connu = bool(ingredients and len(ingredients.strip()) >= 3)
    if connu:
        # La mention « peut contenir… » placée en fin de liste relève des traces.
        morceaux = re.split(AMBIGUS, normaliser(ingredients), maxsplit=1)
        contient |= reperer(morceaux[0])
        if len(morceaux) > 1:
            traces |= reperer(morceaux[-1])
    res = {}
    for cle in NOMS:
        if cle in contient:
            res[cle] = "contient"
        elif cle in traces:
            res[cle] = "traces"
        else:
            res[cle] = "non_declare" if connu else "inconnu"
    return res


def a_exclure(st: dict[str, str]) -> list[str]:
    """Allergènes pour lesquels le produit ne doit PAS être proposé à une personne allergique."""
    return [c for c, s in st.items() if s != "non_declare"]


PHRASES = {
    "contient": "contient : {nom}",
    "traces": "traces possibles de {nom}",
    "non_declare": "{nom} : non mentionné dans la liste d'ingrédients (à vérifier sur l'emballage)",
    "inconnu": "{nom} : information absente de la fiche, je ne peux pas me prononcer",
}


def phrase(cle: str, statut: str) -> str:
    return PHRASES[statut].format(nom=NOMS[cle])
