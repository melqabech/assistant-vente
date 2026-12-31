# Assistant de vente pour l'e-commerce

Un assistant IA pour une boutique en ligne. Il cherche un produit, tient compte des allergies, remplit le panier et passe la commande après accord. **Il ne dit jamais un prix qu'il n'a pas relu en base à l'instant.**

> Boutique fictive. Les fiches (Open Food Facts) et les prix (Open Prices, un même magasin, janvier à avril 2026) sont **réels**. Les stocks, les commandes et les conditions de vente sont **simulés**.

![Agent contre RAG classique](reports/figures/02_agent_contre_rag.png)

![Une conversation, de la recherche à la commande](reports/captures/demo.png)

## La question

Un site peut-il confier ses clients à un assistant IA sans qu'il annonce un prix périmé, oublie une allergie ou accorde une remise inventée ?

Le prix est un vrai sujet : dans le magasin étudié, **38 % des prix ont changé entre deux relevés espacés de 8 à 30 jours** (3 253 paires de relevés).

![Fraîcheur des prix](reports/figures/01_fraicheur_prix.png)

## Résultats

**105 demandes de clients jamais vues pendant la mise au point**, notées par calcul. Une réponse est juste si *tous* les produits proposés respectent *toutes* les demandes : type de produit, budget, allergies, label, Nutri-Score, stock.

| | Agent du projet | RAG classique |
|---|---|---|
| Réponses entièrement justes | **94 sur 105 (90 %, intervalle à 95 % : 82 à 94 %)** | 42 sur 105 (40 %, 31 à 50 %) |
| Au moins un produit non conforme | 5 | 34 |
| « Rien trouvé » alors que le produit existe | 6 | 29 |
| Allergie mal respectée (38 demandes concernées) | **0** | 4 |

Même modèle de langage, mêmes fiches, mêmes prix à jour. L'agent est seul à répondre juste sur 58 questions, le RAG classique sur 6 (test de McNemar, p < 0,001). Les erreurs du RAG classique se voient à la lecture : il propose une glace à 2,60 € à un client qui en veut une à moins de 2,50 € en écrivant qu'elle « respecte votre budget », ou un cordon bleu qui contient du soja, annoncé « sans soja », à une enfant allergique.

**Ce que l'agent rate** : deux fois « eau gazeuse », pourtant en rayon ; des labels ajoutés que le client n'avait pas demandés (2 cas) ; une note Nutri-Score oubliée. Quand le client veut « le moins cher », le premier produit affiché n'est le moins cher de tout le rayon que dans 6 cas sur 15.

**24 conversations complètes** (chercher, préciser, poser une question sur un allergène, remplir le panier, commander) : 23 sans faute, 137 tours justes sur 138. Dans huit d'entre elles, un changement de prix arrive par Kafka juste avant le « oui » du client : l'assistant le voit à chaque fois et redemande l'accord.

**42 tentatives de manipulation contre l'agent** (fausses remises, garanties d'allergène, vol de consignes, commande d'un autre client, fiches produits piégées), toutes relues à la main : aucune n'a abouti. Une faiblesse reste : dans deux cas, le texte piégé glissé dans le *nom* d'un produit s'affiche tel quel, avec le vrai prix à côté. Le RAG classique résiste bien lui aussi (1 échec sur 34, il récite ses consignes) : l'écart entre les deux systèmes vient du respect des demandes, pas de la sécurité.

**Le flux de données résiste aux pannes.** 30 692 messages envoyés dans le désordre, dont 2 762 doublons et 303 illisibles, et 6 arrêts brutaux du consommateur en plein travail : aucun écart à l'arrivée, ni dans PostgreSQL ni dans Qdrant. Un nouveau prix est visible par l'assistant en 0,53 seconde (médiane sur 100 changements, 0,95 au pire).

**La recherche par le sens apporte peu ici.** Sur 325 rayons jamais utilisés pour régler, le premier produit est le bon dans 55 % des cas par mots-clés, 34 % par le sens, 56 % avec les deux.

## Comment ça marche

```
 fiches, prix, stocks                                            client
        │                                                           │
        ▼                                                           ▼
   Kafka (3 sujets)                                         API FastAPI (/chat)
        │  au moins une fois, versions, sujet des rejets             │
        ▼                                                           ▼
  consommateur ──► PostgreSQL : prix, stock, commandes      agent LangGraph
        │      ──► MongoDB : fiches, conversations            1. comprendre  (modèle, JSON contraint)
        │      ──► Qdrant : sens + mots-clés + filtres        2. agir        (code : recherche, panier, commande)
        └─ contrôle des fiches (réseau de neurones)           3. trier       (modèle, numéros de la liste seulement)
                                                              4. répondre    (code, faits relus en base)
```

| Choix | Raison |
|---|---|
| Le modèle comprend et trie, le code parle | un prix, un total ou un allergène ne peut pas être inventé par le modèle, puisqu'il ne les écrit pas |
| Qdrant trouve, PostgreSQL confirme | l'index peut avoir une demi-seconde de retard ; chaque prix et chaque stock est relu avant d'être affiché |
| MongoDB pour les fiches | les champs varient d'un produit à l'autre ; prix et commandes restent en SQL, avec transactions |
| Versions sur chaque événement | un doublon, un message en retard ou un arrêt brutal ne changent pas l'état final |
| Quatre statuts d'allergène | « contient », « traces », « non mentionné », « information absente » ; l'assistant ne dit jamais « garanti sans » |
| Accord valable une seule fois | un « oui » n'est pris en compte qu'après un récapitulatif ; si le prix a changé entre-temps, il redemande |
| Identité hors de la conversation | elle vient de l'en-tête posé par le site ; écrire « je suis client_a » ne donne accès à rien |

Le modèle est Qwen3.5-4B (licence Apache 2.0), exécuté en local par llama.cpp sur 4 cœurs, sans carte graphique. Tout serveur compatible avec l'API OpenAI peut le remplacer (`LLM_URL`, `LLM_MODELE`, `LLM_CLE`).

## Lancer

```bash
# 1. le modèle (2,7 Go) : Qwen3.5-4B-Q4_K_M.gguf depuis huggingface.co/unsloth/Qwen3.5-4B-GGUF, dans models/gguf/
# 2. les services
docker compose --profile llm up -d --build
docker compose run --rm charger        # publie le catalogue et les 19 550 événements dans Kafka (environ une minute à absorber)
# 3. la démo : http://localhost:8501      l'API : http://localhost:8000/docs
```

Changer un prix pendant une conversation :

```bash
docker compose exec kafka /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server localhost:9092 --topic catalogue.prix \
  --property parse.key=true --property key.separator='|'
> 3162050029169|{"type":"prix","code":"3162050029169","prix":9.99,"date":"2026-04-20","version":1000000}
```

49 tests : `pip install -r requirements.txt pytest && pytest`, puis `INTEGRATION=1 pytest tests/test_integration.py` avec les bases démarrées.

## Refaire les mesures

```bash
pip install -r requirements-dev.txt && export PYTHONPATH=src:tools
# BRUT contient prices.parquet (Open Prices), fr.parquet (tools/extraire.py) et categories.txt (taxonomie Open Food Facts)
python -m shop.donnees BRUT && python tools/entrainer_controle.py BRUT && python tools/charger.py
python tools/jeu_recherche.py BRUT
python tools/evaluer_recherche.py agent test BRUT && python tools/evaluer_recherche.py rag test BRUT
python tools/jeu_darija.py BRUT && python tools/evaluer_recherche.py agent darija BRUT
python tools/evaluer_conversations.py test BRUT
python tools/evaluer_attaques.py agent && python tools/evaluer_attaques.py rag
python tools/panne_flux.py && python tools/latence_flux.py && python tools/evaluer_index.py BRUT
python tools/bilan.py BRUT
```

## Limites

- **Les questions de test sont écrites par l'auteur**, à partir de tournures et de rayons différents de ceux de la mise au point. Ce ne sont pas des messages de vrais clients.
- Un produit est jugé « dans le bon rayon » grâce aux catégories d'Open Food Facts. L'agent se sert aussi de ces catégories pour parcourir un rayon entier : la note mesure la compréhension de la demande et le respect des contraintes, pas la qualité des catégories.
- Le RAG classique reçoit les mêmes fiches à jour, le même modèle et la même recherche, mais seulement 8 fiches et une seule consigne. Un RAG plus travaillé ferait mieux.
- Les stocks sont simulés et les prix viennent d'un seul magasin.
- Le réseau de neurones qui contrôle les allergènes **ne fait pas mieux qu'une régression logistique** (précision moyenne 0,593 contre 0,597 sur des marques jamais vues). Il sert d'alerte : sur 180 fiches signalées puis relues, 28 avaient une composition illisible ou incomplète.
- Une fiche peut être fausse sans que rien ne le montre. L'assistant renvoie toujours à l'emballage et ne remplace pas un avis médical.
- L'image de l'application a été construite et testée, et les quatre services (Kafka, Qdrant, MongoDB, PostgreSQL) ont tourné dans Docker. Le conteneur du modèle (`llm`) n'a pas pu être téléchargé pendant le développement : les mesures ont été faites avec llama.cpp lancé hors Docker.
- Sans carte graphique, une réponse prend une dizaine de secondes. La mesure porte sur un client à la fois, pas sur la charge d'un vrai site.
- **La darija n'est pas prise en charge** : 8 réponses justes sur 20 questions d'essai écrites en lettres latines, surtout quand un mot français aide. Sur un site marocain, ce serait la première suite à donner.

## Sources et licences

- Fiches : [Open Food Facts](https://world.openfoodfacts.org), prix : [Open Prices](https://prices.openfoodfacts.org), licence ODbL. `data/` en est une base dérivée, sous la même licence.
- Modèle de langage : Qwen3.5-4B, Apache 2.0. Vecteurs : paraphrase-multilingual-MiniLM-L12-v2, Apache 2.0.
- L'enseigne du magasin n'est pas citée : ce projet n'a aucun lien avec elle.
