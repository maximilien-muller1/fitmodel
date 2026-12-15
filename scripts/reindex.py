# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "elasticsearch==8.15.1",
#     "pymongo==4.9.1",
# ]
# ///
"""Index Elasticsearch `models` : son mapping (le type de chaque champ) et sa reconstruction depuis Mongo.

Lancement depuis la racine du dépôt : `uv run scripts/reindex.py`
(uv lit les dépendances déclarées en haut de ce fichier et les installe tout seul)
"""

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
        # plus un sous-champ name.keyword pour le tri et la correspondance exacte
        "name": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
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
