# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "elasticsearch==8.15.1",
#     "pymongo==4.9.1",
#     "redis==5.0.8",
# ]
# ///
"""Index Elasticsearch `models` : son mapping (le type de chaque champ) et sa reconstruction depuis Mongo.

Le script supprime l'index, le recrée avec le mapping ci-dessous, puis y recopie tous les documents de la
collection Mongo `clean`. Aucune requête vers Hugging Face : on peut reconstruire l'index à tout moment,
sans re-scraper. Il vide ensuite le cache des recherches de l'API (Redis, lot 7), qui décrit l'ancien index.

Lancement depuis la racine du dépôt : `uv run scripts/reindex.py`
(uv lit les dépendances déclarées en haut de ce fichier et les installe tout seul)
"""

import os
import sys

import redis
from elasticsearch import Elasticsearch, helpers
from pymongo import MongoClient

# Adresses des bases : localhost depuis le Mac, noms des services ("mongo", "elasticsearch") depuis Docker Compose
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "fitmodel")
ES_URL = os.getenv("ES_URL", "http://localhost:9200")
ES_INDEX = os.getenv("ES_INDEX", "models")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
# Préfixe des recherches mises en cache par l'API (le même que dans api/fitmodel_api/redis_store.py)
SEARCH_CACHE_PREFIX = "fitmodel:search:"

# --- Réglages de l'index ---
SETTINGS = {
    # Un seul shard (morceau d'index) : quelques milliers de documents y tiennent largement
    "number_of_shards": 1,
    # Aucune réplique : en local il n'y a qu'un nœud Elasticsearch, une copie de secours ne pourrait aller nulle part
    # (avec 1 réplique, le cluster resterait en état "yellow")
    "number_of_replicas": 0,
}

# --- Mapping : le type de chaque champ, choisi explicitement (justifications : docs/decisions.md) ---
MAPPINGS = {
    # "strict" : un document qui contient un champ absent de cette liste est refusé,
    # au lieu de laisser Elasticsearch deviner son type (mapping dynamique)
    "dynamic": "strict",
    "properties": {
        # Identifiant "organisation/nom" : valeur exacte (keyword), jamais découpée en mots
        "model_id": {"type": "keyword"},
        # Organisation qui publie le modèle (facebook, Qwen…) : filtre et compteur par organisation
        "author": {"type": "keyword"},
        # Nom du modèle : "text" pour trouver "bart" dans "bart-large-cnn" (découpé sur les tirets),
        # plus un sous-champ name.keyword pour le tri et la correspondance exacte, et un sous-champ
        # name.suggest pour l'autocomplétion (lot 9) : search_as_you_type indexe aussi les débuts de mots
        # ("b", "ba", "bar"…), donc "bar" trouve "bart-large-cnn" pendant que l'utilisateur tape
        "name": {
            "type": "text",
            "fields": {"keyword": {"type": "keyword"}, "suggest": {"type": "search_as_you_type"}},
        },
        # Valeurs exactes pour les filtres et leurs compteurs : en "text", "apache-2.0" serait découpé
        # en "apach" et "2.0" et les compteurs seraient faux. Un champ peut contenir une liste de valeurs
        # (il n'y a pas de type "tableau" dans Elasticsearch)
        "task": {"type": "keyword"},
        "license": {"type": "keyword"},
        "languages": {"type": "keyword"},
        "libraries": {"type": "keyword"},
        "datasets": {"type": "keyword"},
        # Téléchargements du dernier mois : entier pour trier et booster par popularité (lot 9) ;
        # long plutôt qu'integer car un compteur ne fait que grandir
        "downloads": {"type": "long"},
        # Likes : integer suffit (plafond à 2,1 milliards)
        "likes": {"type": "integer"},
        # Taille en milliards de paramètres (0.4, 8…) : décimal pour filtrer "moins de 8 milliards"
        "params_billions": {"type": "float"},
        # Date de dernière mise à jour : type date pour filtrer ("mis à jour en 2026") et trier
        "last_modified": {"type": "date"},
        # Texte de la fiche : recherche plein texte avec l'analyzer anglais
        # (racines des mots : "summarizing" et "summarization" deviennent tous les deux "summar")
        "description": {"type": "text", "analyzer": "english"},
        # Lien vers la fiche : seulement affiché, jamais cherché, donc pas indexé
        "url": {"type": "keyword", "index": False},
    },
}

# Les champs déclarés dans le mapping : ce sont les seuls qu'on envoie à Elasticsearch
FIELDS = list(MAPPINGS["properties"])


def to_es_document(clean_doc):
    """Garde seulement les champs du mapping qui ont une valeur (le _id interne de Mongo, par exemple, est ignoré)."""
    return {field: clean_doc[field] for field in FIELDS if clean_doc.get(field) is not None}


def index_actions(clean_docs):
    """Une action d'indexation par modèle, pour l'API bulk d'Elasticsearch.

    _id = model_id : réindexer un modèle remplace son document au lieu d'en créer un deuxième.
    """
    for doc in clean_docs:
        yield {"_index": ES_INDEX, "_id": doc["model_id"], "_source": to_es_document(doc)}


def clear_search_cache(client):
    """Efface les recherches mises en cache par l'API : elles décrivent l'ancien index (lot 7).

    Renvoie le nombre de recherches effacées, ou None si Redis ne répond pas : dans ce cas, le cache
    expirera de lui-même (SEARCH_CACHE_TTL_SECONDS, 10 minutes au plus).
    """
    try:
        # SCAN parcourt les clés par petits paquets sans bloquer Redis, contrairement à KEYS
        keys = list(client.scan_iter(match=SEARCH_CACHE_PREFIX + "*"))
        if keys:
            client.delete(*keys)
        return len(keys)
    except redis.RedisError:
        return None


def main():
    es = Elasticsearch(ES_URL)
    mongo = MongoClient(MONGO_URI)
    clean = mongo[MONGO_DB]["clean"]

    total = clean.count_documents({})
    if total == 0:
        print("Attention : la collection clean est vide (lancer d'abord la collecte puis le nettoyage)")

    # 1) On repart de zéro : suppression de l'index s'il existe, puis recréation avec notre mapping
    es.indices.delete(index=ES_INDEX, ignore_unavailable=True)
    es.indices.create(index=ES_INDEX, settings=SETTINGS, mappings=MAPPINGS)

    # 2) Envoi de tous les documents par paquets (API bulk) : bien plus rapide qu'une requête par document
    indexed, errors = helpers.bulk(es, index_actions(clean.find()), raise_on_error=False)

    # 3) Bilan : les documents refusés (mauvais type, champ inconnu…) sont affichés, pas ignorés en silence
    es.indices.refresh(index=ES_INDEX)
    print(f"{indexed}/{total} modèles indexés dans '{ES_INDEX}', {len(errors)} refusés")
    for error in errors[:5]:
        print("  refusé :", error)
    mongo.close()

    # 4) Les recherches gardées en cache par l'API décrivent l'ancien index : on les efface
    cleared = clear_search_cache(redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2))
    if cleared is None:
        print("Redis injoignable : le cache des recherches expirera de lui-même (10 minutes au plus)")
    else:
        print(f"{cleared} recherche(s) effacée(s) du cache de l'API")
    # Code de sortie 1 s'il y a eu des refus : la CI (ou Docker Compose) voit que la réindexation a échoué
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
