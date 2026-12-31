"""Crée les bases et publie le catalogue puis tous les événements réels dans Kafka."""
from shop import documents, donnees, evenements, sql, vecteurs

if __name__ == "__main__":
    sql.initialiser(vider=True)
    documents.initialiser(vider=True)
    vecteurs.creer_collection(vider=True)
    evenements.vider_sujets()
    p = evenements.producteur()
    n = evenements.publier(p, ({"type": "fiche", "version": 1, **f} for f in donnees.lire("catalogue.jsonl")))
    m = evenements.publier(p, donnees.lire("evenements.jsonl"))
    print(n, "fiches et", m, "événements publiés")
