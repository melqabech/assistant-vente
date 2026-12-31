"""Questions sur la boutique : on renvoie le passage validé par la boutique, sans le reformuler."""
from functools import lru_cache

import numpy as np
import yaml

from .. import config, vecteurs


@lru_cache
def _index():
    conf = yaml.safe_load((config.CONFIG / "boutique.yaml").read_text(encoding="utf-8"))
    paires = [(q, i) for i in conf["infos"] for q in i["questions"]]
    v = np.array(list(vecteurs.dense().embed([q for q, _ in paires])))
    return conf, paires, v / np.linalg.norm(v, axis=1, keepdims=True)


def repondre(question: str) -> dict | None:
    conf, paires, v = _index()
    q = next(iter(vecteurs.dense().embed([question])))
    s = v @ (q / np.linalg.norm(q))
    k = int(s.argmax())
    return {**paires[k][1], "score": float(s[k])} if s[k] >= conf["seuil_pertinence"] else None
