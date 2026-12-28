"""Stockage MongoDB : les deux collections du projet, leur schéma et leurs index.

- `raw`   : la fiche telle que scrapée (D3, D8). Schéma volontairement souple : seuls les champs qui
            identifient la collecte sont obligatoires.
- `clean` : la fiche nettoyée (lot 3), copiée ensuite dans Elasticsearch (lot 5). Schéma strict, aligné
            sur le mapping de l'index `models` (scripts/reindex.py) : un document mal formé est refusé
            par MongoDB au moment de l'écriture, pas découvert plus tard à l'indexation.

Toute la base est décrite ici. Le spider (écriture dans `raw`) et le nettoyage (`raw` -> `clean`)
appellent `prepare_database` au démarrage. La fonction est idempotente : on peut la relancer à chaque
démarrage, elle crée ce qui manque et met à jour les schémas sans toucher aux documents.

Lancement seul (crée les collections et les index) : `uv run python -m fitmodel_scraper.storage`
"""

import os

from pymongo import ASCENDING, MongoClient
from pymongo.database import Database

# Adresse de MongoDB : localhost hors Docker, "mongo" (nom du service) depuis Docker Compose
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "fitmodel")

RAW = "raw"
CLEAN = "clean"

# Types BSON réutilisés dans les schémas
STRING_LIST = {"bsonType": "array", "items": {"bsonType": "string"}}
INTEGER = {"bsonType": ["int", "long"], "minimum": 0}  # un compteur n'est jamais négatif

# --- Schéma de `raw` : souple ---
# raw garde les valeurs telles qu'affichées (« 1.65k », « 0.4B params ») et un champ peut manquer si le site
# change : on exige seulement de quoi identifier le document et retrouver d'où il vient.
RAW_SCHEMA = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["model_id", "url", "task", "scraped_at"],
        "properties": {
            "model_id": {"bsonType": "string", "minLength": 1},  # clé de dédoublonnage (D4)
            "url": {"bsonType": "string"},
            "task": {"bsonType": "string"},
            "scraped_at": {"bsonType": "string"},  # date ISO écrite par le spider
        },
        # Pas de additionalProperties: false : raw accepte tout autre champ (D8)
    }
}

# --- Schéma de `clean` : strict ---
# Chaque champ indexé par Elasticsearch a ici le type attendu par le mapping (D12).
CLEAN_SCHEMA = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["model_id", "name", "task", "license", "languages", "libraries", "datasets", "url"],
        "additionalProperties": False,  # un champ inconnu est refusé, comme `dynamic: strict` dans Elasticsearch
        "properties": {
            "_id": {"bsonType": "objectId"},  # identifiant interne de MongoDB (jamais envoyé à Elasticsearch)
            "model_id": {"bsonType": "string", "minLength": 1},
            "author": {"bsonType": "string"},  # organisation, absente pour les rares modèles sans organisation
            "name": {"bsonType": "string", "minLength": 1},
            "task": {"bsonType": "string"},
            "license": {"bsonType": "string", "minLength": 1},  # licence unifiée, "unknown" si non déclarée
            "languages": STRING_LIST,  # listes vides acceptées : « aucune langue déclarée »
            "libraries": STRING_LIST,
            "datasets": STRING_LIST,
            "downloads": INTEGER,  # absent si la fiche ne l'affiche pas (voir missing_fields)
            "likes": INTEGER,
            "params_billions": {"bsonType": ["double", "int", "null"], "minimum": 0},
            "last_modified": {"bsonType": "date"},  # vraie date : tri et filtres par période
            "description": {"bsonType": "string"},
            "url": {"bsonType": "string"},
            # Champs de suivi, propres à Mongo (reindex.py n'envoie que les champs du mapping)
            "cleaned_at": {"bsonType": "date"},
            "missing_fields": STRING_LIST,  # champs que la fiche n'affichait pas (marquage, lot 3)
        },
    }
}

SCHEMAS = {RAW: RAW_SCHEMA, CLEAN: CLEAN_SCHEMA}


def ensure_collection(db: Database, name: str, schema: dict) -> None:
    """Crée la collection avec son schéma, ou met à jour le schéma si elle existe déjà."""
    # validationLevel "strict" : le schéma s'applique à chaque insertion et mise à jour
    # validationAction "error" : un document non conforme est refusé (et non simplement journalisé)
    options = {"validator": schema, "validationLevel": "strict", "validationAction": "error"}
    if name in db.list_collection_names():
        # collMod change le schéma d'une collection existante sans toucher à ses documents
        db.command("collMod", name, **options)
    else:
        db.create_collection(name, **options)


def ensure_indexes(db: Database) -> None:
    """Les seuls index du projet : un index unique sur model_id dans chaque collection (justification : D15)."""
    for name in (RAW, CLEAN):
        # unique : MongoDB refuse un deuxième document avec le même model_id (pas de doublon, D4) ;
        # c'est aussi l'index qu'utilise chaque upsert pour retrouver le document à mettre à jour
        # (nom par défaut "model_id_1", le même que celui créé par le lot 1 : pas de conflit sur une base existante)
        db[name].create_index([("model_id", ASCENDING)], unique=True)


def prepare_database(db: Database) -> None:
    """Prépare la base : collections, schémas et index. Sans effet si tout est déjà en place."""
    for name, schema in SCHEMAS.items():
        ensure_collection(db, name, schema)
    ensure_indexes(db)


def get_database(uri: str = MONGO_URI, db_name: str = MONGO_DB) -> tuple[MongoClient, Database]:
    """Connexion à MongoDB. Renvoie aussi le client, pour pouvoir fermer la connexion."""
    client = MongoClient(uri)
    return client, client[db_name]


def main() -> None:
    client, db = get_database()
    prepare_database(db)
    for name in SCHEMAS:
        indexes = sorted(db[name].index_information())
        print(f"{name} : {db[name].count_documents({})} documents, index {indexes}")
    client.close()


if __name__ == "__main__":
    main()
