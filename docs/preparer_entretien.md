# Préparer l'entretien

## Le projet en trois phrases

Un site marchand veut confier ses clients à un assistant IA, mais un prix périmé ou une allergie oubliée coûte cher. J'ai construit un agent où le modèle de langage comprend la demande et trie les produits, tandis que le code écrit tous les faits après les avoir relus en base. J'ai ensuite cassé le flux de données, essayé de manipuler l'assistant et comparé ses réponses à celles d'un RAG classique.

## Questions probables

**Pourquoi ne pas laisser le modèle répondre avec les fiches dans sa consigne ?**
C'est le RAG classique que j'ai mesuré, voir le README. Il lit quelques fiches seulement, recopie parfois mal et une fiche piégée peut lui donner des ordres. Dans l'agent, le modèle ne renvoie qu'un JSON contraint ou des numéros de la liste.

**Pourquoi Kafka pour une boutique ?**
Pour quelques milliers de produits, une tâche planifiée pourrait suffire. Kafka se justifie quand prix et stocks viennent de plusieurs systèmes et doivent arriver en moins d'une seconde, avec la possibilité de tout rejouer. Ici je l'ai utilisé pour prouver qu'un arrêt brutal ne perd rien.

**« Au moins une fois » ou « exactement une fois » ?**
Au moins une fois, avec des écritures qui supportent les doublons : chaque événement porte une version et une version plus ancienne n'écrase jamais une plus récente. Le consommateur ne valide sa position qu'après l'écriture dans les trois bases.

**Pourquoi trois bases ?**
PostgreSQL pour ce qui doit être exact (prix, stock, commandes, transactions). MongoDB pour des fiches aux champs variables et les conversations, effacées après 30 jours. Qdrant pour chercher. Pour une petite boutique, PostgreSQL seul avec pgvector ferait l'affaire.

**Que se passe-t-il si deux clients achètent le dernier article ?**
Les lignes de stock sont verrouillées pendant la transaction. Test : 20 acheteurs simultanés pour 5 articles donnent exactement 5 commandes.

**Et si le modèle tombe en panne ?**
L'assistant l'annonce et donne de simples résultats de recherche. Un accord (« oui ») est reconnu par le code, sans modèle.

**La recherche par le sens apporte-t-elle quelque chose ?**
Peu, ici. Sur 325 rayons jamais utilisés pour régler, le premier produit est le bon dans 55 % des cas par mots-clés, 34 % par le sens et 56 % avec les deux. J'ai donc réduit le poids du sens à 0,2.

**À quoi sert le réseau de neurones ?**
À signaler une fiche qui devrait mentionner un allergène et ne le fait pas. Il ne fait pas mieux qu'une régression logistique, donc en production je garderais la plus simple.

## À ne pas dire

- « Des données de Global Online Solutions » : tout vient d'Open Food Facts et d'Open Prices.
- « De vrais clients » : les questions sont écrites par moi, les stocks et les commandes sont simulés.
- « Garanti sans allergène » : l'assistant ne le dit jamais.
- « Exactement une fois » : c'est au moins une fois, avec des écritures sans effet double.
- LangChain, Spark et Airflow ne sont pas utilisés ici. Airflow l'est dans la plateforme de détection de fraude.
