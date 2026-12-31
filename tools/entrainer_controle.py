"""Entraîne le contrôle des fiches (PyTorch) et le compare à une régression logistique.

Apprentissage sur les fiches françaises d'Open Food Facts dont les ingrédients sont connus, hors produits
du magasin ; validation et test sur des marques absentes de l'apprentissage.
"""
import json
import sys
import time
import zlib
from pathlib import Path

import duckdb
import numpy as np
import torch
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import average_precision_score

from shop import allergenes, config, controle_fiches as cf, donnees

brut = Path(sys.argv[1])
torch.manual_seed(0); np.random.seed(0); torch.set_num_threads(4)
magasin = {f["code"] for f in donnees.lire("catalogue.jsonl")}
cats = donnees.noms_categories(brut / "categories.txt")
df = duckdb.sql(f"""select * from read_parquet('{brut / 'fr.parquet'}')
    where ingredients_fr is not null and length(ingredients_fr)>=3 and length(coalesce(nom,''))>=3""").df()
df = df.astype(object).where(df.notna(), None)
textes, Y, groupe, dans = [], [], [], []
for r in df.to_dict("records"):
    f = donnees._fiche(r, cats)
    textes.append(cf.texte(f)); Y.append([f["allergenes"][c] == "contient" for c in cf.CLES])
    groupe.append(zlib.crc32(allergenes.normaliser(f["marque"] or f["code"]).encode()) % 20); dans.append(f["code"] in magasin)
Y, groupe, dans = np.array(Y, np.float32), np.array(groupe), np.array(dans)
tr, va, te = (groupe > 1) & ~dans, (groupe == 0) & ~dans, (groupe == 1) & ~dans
print(len(Y), "fiches ; apprentissage", tr.sum(), "validation", va.sum(), "test", te.sum(), "magasin", dans.sum(), flush=True)

J = [torch.tensor(cf.jetons(t)) for t in textes]


class Reseau(torch.nn.Module):
    def __init__(self, d=96):
        super().__init__()
        self.emb = torch.nn.EmbeddingBag(cf.TAILLE, d, mode="mean")
        self.suite = torch.nn.Sequential(torch.nn.LayerNorm(d), torch.nn.Linear(d, 192), torch.nn.GELU(),
                                         torch.nn.Dropout(0.2), torch.nn.Linear(192, len(cf.CLES)))

    def forward(self, ids, debuts):
        return self.suite(self.emb(ids, debuts))


def lots(idx, taille):
    for k in range(0, len(idx), taille):
        b = [J[i] for i in idx[k:k + taille]]
        yield idx[k:k + taille], torch.cat(b), torch.tensor([0] + [len(x) for x in b[:-1]]).cumsum(0)


def predire(net, idx):
    net.eval()
    with torch.no_grad():
        return torch.cat([net(i, d) for _, i, d in lots(idx, 4096)]).sigmoid().numpy()


def ap(P, idx):
    return {c: float(average_precision_score(Y[idx, j], P[:, j])) for j, c in enumerate(cf.CLES) if Y[idx, j].sum() >= 10}


itr, iva, ite, ima = (np.flatnonzero(x) for x in (tr, va, te, dans))
net, meilleur, etat = Reseau(), 0, None
opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=1e-4)
t0 = time.time()
for ep in range(6):
    net.train()
    for sel, ids, deb in lots(np.random.permutation(itr), 512):
        opt.zero_grad()
        torch.nn.functional.binary_cross_entropy_with_logits(net(ids, deb), torch.tensor(Y[sel])).backward()
        opt.step()
    m = np.mean(list(ap(predire(net, iva), iva).values()))
    print("époque", ep, "AP moyenne validation", round(m, 4), round(time.time() - t0), "s", flush=True)
    if m > meilleur:
        meilleur, etat = m, {k: v.clone() for k, v in net.state_dict().items()}
net.load_state_dict(etat)

hv = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=2 ** 18, preprocessor=allergenes.normaliser)
X = hv.transform(textes)
lin = [SGDClassifier(loss="log_loss", alpha=1e-6, max_iter=6, random_state=0, n_jobs=4).fit(X[itr], Y[itr, j]) for j in range(len(cf.CLES))]
Pl = lambda idx: np.stack([m.predict_proba(X[idx])[:, 1] for m in lin], 1)

# Seuil par allergène : 1 % de fausses alertes au plus sur la validation (produits qui n'ont pas l'allergène).
Pv = predire(net, iva)
seuils = {c: float(max(np.quantile(Pv[Y[iva, j] == 0, j], 0.99), 0.5)) for j, c in enumerate(cf.CLES)}


def rappel(P, idx, s):
    r = {}
    for j, c in enumerate(cf.CLES):
        y = Y[idx, j] == 1
        if y.sum() >= 10:
            r[c] = {"n": int(y.sum()), "detectes": float((P[y, j] >= s[c]).mean()), "fausses_alertes": float((P[~y, j] >= s[c]).mean())}
    return r


Pt, Pm = predire(net, ite), predire(net, ima)
Pvl = Pl(iva); sl = {c: float(max(np.quantile(Pvl[Y[iva, j] == 0, j], 0.99), 0.0)) for j, c in enumerate(cf.CLES)}
res = {"n": {"apprentissage": int(tr.sum()), "validation": int(va.sum()), "test": int(te.sum()), "magasin": int(dans.sum())},
       "ap_test_reseau": ap(Pt, ite), "ap_test_lineaire": ap(Pl(ite), ite), "ap_magasin_reseau": ap(Pm, ima),
       "rappel_test": rappel(Pt, ite, seuils), "rappel_test_lineaire": rappel(Pl(ite), ite, sl), "rappel_magasin": rappel(Pm, ima, seuils), "seuils": seuils}
config.MODELES.mkdir(exist_ok=True)
(config.MODELES / "controle_allergenes.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
net.eval()
torch.onnx.export(net, (torch.tensor([1, 2, 3]), torch.tensor([0, 1])), str(config.MODELES / "controle_allergenes.onnx"),
                  input_names=["ids", "debuts"], output_names=["logits"], dynamic_axes={"ids": {0: "n"}, "debuts": {0: "b"}}, dynamo=False)
for k in ("ap_test_reseau", "ap_test_lineaire", "ap_magasin_reseau"):
    print(k, round(np.mean(list(res[k].values())), 3), {a: round(b, 2) for a, b in res[k].items()})
