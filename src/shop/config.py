"""Réglages lus dans l'environnement (valeurs par défaut : docker compose local)."""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
DONNEES = RACINE / "data"
MODELES = RACINE / "models"
CONFIG = RACINE / "config"

KAFKA = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
QDRANT = os.getenv("QDRANT_URL", "http://localhost:6333")
MONGO = os.getenv("MONGO_URL", "mongodb://localhost:27017")
POSTGRES = os.getenv("POSTGRES_DSN", "postgresql://shop:shop@localhost:5432/shop")
LLM_URL = os.getenv("LLM_URL", "http://localhost:8081/v1")
LLM_MODELE = os.getenv("LLM_MODELE", "local")

COLLECTION = os.getenv("QDRANT_COLLECTION", "produits")
BASE_MONGO = os.getenv("MONGO_DB", "shop")
MODELE_DENSE = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODELE_CREUX = "Qdrant/bm25"

SUJET_FICHES = "catalogue.fiches"
SUJET_PRIX = "catalogue.prix"
SUJET_STOCK = "catalogue.stock"
SUJET_REJETS = "catalogue.rejets"
SUJETS = [SUJET_FICHES, SUJET_PRIX, SUJET_STOCK]

# Magasin réel dont les prix sont rejoués (Open Prices), et fenêtre où les relevés sont denses.
MAGASIN_OPEN_PRICES = 1920
DEBUT, FIN = "2026-01-10", "2026-04-20"
