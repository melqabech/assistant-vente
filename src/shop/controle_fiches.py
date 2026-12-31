"""Contrôle des fiches par un réseau de neurones : « ce produit devrait déclarer tel allergène ».

Le modèle lit le nom, la marque et les catégories, jamais les ingrédients. Il sert uniquement à lever
une alerte pour l'équipe catalogue : il ne rassure jamais un client et ne retire jamais un allergène.
"""
import json
import zlib
from functools import lru_cache

import numpy as np

from . import allergenes, config

TAILLE = 2 ** 17
CLES = list(allergenes.NOMS)


def texte(f: dict) -> str:
    return " ".join([f.get("nom") or "", f.get("nom_generique") or "", f.get("marque") or "",
                     " ".join(f.get("categories_fr") or [])])


def jetons(t: str, maxi: int = 256) -> list[int]:
    """Mots entiers et trigrammes à quintigrammes de lettres, hachés (robuste aux fautes et abréviations)."""
    res = []
    for mot in allergenes.normaliser(t).replace("'", " ").replace(",", " ").split():
        res.append(zlib.crc32(("m:" + mot).encode()) % TAILLE)
        bord = f"<{mot}>"
        for n in (3, 4, 5):
            res += [zlib.crc32(bord[i:i + n].encode()) % TAILLE for i in range(len(bord) - n + 1)]
    return res[:maxi] or [0]


@lru_cache
def _session():
    chemin = config.MODELES / "controle_allergenes.onnx"
    if not chemin.exists():
        return None, None
    import onnxruntime as ort
    seuils = json.loads((config.MODELES / "controle_allergenes.json").read_text())["seuils"]
    opt = ort.SessionOptions()
    opt.log_severity_level = 3
    return ort.InferenceSession(str(chemin), opt, providers=["CPUExecutionProvider"]), seuils


def probabilites(textes: list[str]) -> np.ndarray:
    s, _ = _session()
    listes = [jetons(t) for t in textes]
    ids = np.array([j for l in listes for j in l], dtype=np.int64)
    debuts = np.cumsum([0] + [len(l) for l in listes[:-1]], dtype=np.int64)
    logits = s.run(None, {"ids": ids, "debuts": debuts})[0]
    return 1 / (1 + np.exp(-logits))


def alertes(f: dict) -> list[str]:
    """Allergènes attendus au vu du produit, alors que la liste d'ingrédients ne les mentionne pas."""
    s, seuils = _session()
    if s is None:
        return []
    p = probabilites([texte(f)])[0]
    return [c for c, x in zip(CLES, p) if x >= seuils[c] and f["allergenes"][c] == "non_declare"]
