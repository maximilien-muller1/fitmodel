"""Construction de la requête Elasticsearch de /search, et mise en forme de la réponse.

Fonctions pures, sans accès à Elasticsearch : on peut vérifier la requête produite pour chaque combinaison de
paramètres (tests/test_search.py). L'appel à Elasticsearch est dans main.py.
"""

from dataclasses import dataclass, field
from datetime import date

# Filtres « à facettes » : nom du paramètre d'URL -> champ keyword de l'index (mapping : scripts/reindex.py).
# Chacun a son compteur (agrégation terms) : « licence : mit (12), apache-2.0 (35)… »
FACETS = {
    "task": "task",
    "license": "license",
    "language": "languages",
    "library": "libraries",
    "author": "author",
}
# Nombre maximum de valeurs renvoyées par compteur (les plus fréquentes)
FACET_SIZE = 20

# Champs cherchés par le texte libre : le nom du modèle compte 3 fois plus que la description
TEXT_FIELDS = ["name^3", "description"]
# Tolérance aux fautes de frappe (lot 9) : aucune faute permise sous 5 lettres, 1 de 5 à 7 lettres, 2 au-delà.
# Sous 5 lettres, une faute change souvent de modèle : "bart" ne doit pas trouver "bert" (D28)
FUZZINESS = "AUTO:5,8"
# Bonus de popularité (lot 9) : score final = pertinence × (1 + POPULARITY_WEIGHT × log10(1 + téléchargements)).
# Avec 0,1 : ×1,3 pour 1 000 téléchargements, ×1,6 pour 1 million. Mesuré sur 300 modèles : au-delà de 0,1,
# des modèles très téléchargés mais hors sujet remontent dans le haut des résultats (D29)
POPULARITY_WEIGHT = 0.1

# Tris proposés. "relevance" = score de pertinence d'Elasticsearch (BM25) ; les autres trient sur un champ,
# en mettant à la fin les modèles où ce champ est absent (missing_fields du nettoyage)
SORTS = {
    "relevance": None,
    "downloads": [{"downloads": {"order": "desc", "missing": "_last"}}],
    "likes": [{"likes": {"order": "desc", "missing": "_last"}}],
    "last_modified": [{"last_modified": {"order": "desc", "missing": "_last"}}],
}

# Elasticsearch refuse par défaut d'aller au-delà du 10 000e résultat (index.max_result_window)
MAX_RESULT_WINDOW = 10_000


@dataclass
class SearchParams:
    """Les paramètres de /search, déjà validés par FastAPI."""

    q: str | None = None
    # Valeurs choisies pour chaque facette, ex : {"license": ["mit", "apache-2.0"], "task": ["summarization"]}
    filters: dict[str, list[str]] = field(default_factory=dict)
    max_params: float | None = None  # taille maximum, en milliards de paramètres
    updated_after: date | None = None  # modèles mis à jour depuis cette date
    sort: str = "relevance"
    page: int = 1
    size: int = 10


def text_query(q: str | None) -> dict:
    """Recherche plein texte, ou tous les documents si aucun texte n'est donné."""
    if not q or not q.strip():
        return {"match_all": {}}
    # best_fields : le score vient du champ qui correspond le mieux (nom ou description).
    # fuzziness : un mot mal tapé trouve quand même le bon ("sumarization" -> "summarization") ;
    # prefix_length 1 : la première lettre doit être juste (moins de faux positifs, recherche plus rapide)
    return {
        "multi_match": {
            "query": q.strip(),
            "fields": TEXT_FIELDS,
            "type": "best_fields",
            "fuzziness": FUZZINESS,
            "prefix_length": 1,
        }
    }


def popularity_boost(query: dict) -> dict:
    """Entoure une requête d'un function_score : à pertinence proche, le modèle le plus téléchargé passe devant."""
    return {
        "function_score": {
            "query": query,
            "functions": [
                # 1 + 0,1 × log10(1 + téléchargements) : les deux fonctions s'additionnent (score_mode sum)…
                {"weight": 1},
                {
                    "field_value_factor": {"field": "downloads", "modifier": "log1p", "missing": 0},
                    "weight": POPULARITY_WEIGHT,
                },
            ],
            "score_mode": "sum",
            # … puis multiplient le score de pertinence (boost_mode multiply) : l'effet ne dépend pas de l'échelle
            # des scores, qui varie beaucoup d'une recherche à l'autre
            "boost_mode": "multiply",
        }
    }


def facet_filters(params: SearchParams) -> dict[str, dict]:
    """Un filtre `terms` par facette utilisée : plusieurs valeurs d'une même facette = OU (mit OU apache-2.0)."""
    return {
        name: {"terms": {FACETS[name]: values}}
        for name, values in params.filters.items()
        if name in FACETS and values
    }


def range_filters(params: SearchParams) -> list[dict]:
    """Filtres sur une plage de valeurs (pas de compteur associé)."""
    filters = []
    if params.max_params is not None:
        # Les modèles dont la taille est inconnue sont exclus : on ne peut pas garantir qu'ils tiennent
        filters.append({"range": {"params_billions": {"lte": params.max_params}}})
    if params.updated_after is not None:
        filters.append({"range": {"last_modified": {"gte": params.updated_after.isoformat()}}})
    return filters


def build_search_body(params: SearchParams) -> dict:
    """La requête Elasticsearch complète : résultats filtrés, compteurs par facette et surlignage.

    Compteurs « à facettes disjonctives » : le compteur d'une facette tient compte de tous les filtres SAUF
    du sien. Exemple : avec license=mit, le compteur des licences affiche encore apache-2.0 (35), pour pouvoir
    l'ajouter au filtre, tandis que le compteur des tâches ne compte que les modèles sous licence mit.
    Pour cela, les filtres à facettes sont appliqués aux résultats par `post_filter` (après le calcul des
    agrégations), et chaque agrégation applique elle-même les filtres des autres facettes.
    """
    facets = facet_filters(params)
    body = {
        # Texte + filtres de plage : ils s'appliquent aux résultats ET à tous les compteurs
        # (le tout dans un bonus de popularité : sans texte cherché, les plus téléchargés arrivent en premier)
        "query": popularity_boost({"bool": {"must": text_query(params.q), "filter": range_filters(params)}}),
        # Filtres à facettes : appliqués aux résultats seulement (voir ci-dessus)
        "post_filter": {"bool": {"filter": list(facets.values())}},
        "aggs": {
            name: {
                "filter": {"bool": {"filter": [f for other, f in facets.items() if other != name]}},
                "aggs": {"values": {"terms": {"field": es_field, "size": FACET_SIZE}}},
            }
            for name, es_field in FACETS.items()
        },
        "from_": (params.page - 1) * params.size,
        "size": params.size,
        # Nombre exact de résultats (par défaut, Elasticsearch s'arrête de compter à 10 000)
        "track_total_hits": True,
    }
    if SORTS[params.sort]:
        body["sort"] = SORTS[params.sort]
    if params.q and params.q.strip():
        # Extraits de la description et du nom où apparaissent les mots cherchés, entourés de <mark>
        body["highlight"] = {
            "pre_tags": ["<mark>"],
            "post_tags": ["</mark>"],
            "fields": {
                "description": {"fragment_size": 150, "number_of_fragments": 2},
                "name": {"number_of_fragments": 0},  # 0 = le nom entier, surligné
            },
        }
    return body


# Champs de l'index renvoyés pour chaque résultat (la description complète est trop longue pour une liste)
RESULT_FIELDS = (
    "model_id",
    "author",
    "name",
    "task",
    "license",
    "languages",
    "libraries",
    "downloads",
    "likes",
    "params_billions",
    "last_modified",
    "url",
)


def format_response(es_response: dict, params: SearchParams) -> dict:
    """Réponse d'Elasticsearch -> réponse de l'API (format décrit par les modèles de main.py)."""
    results = []
    for hit in es_response["hits"]["hits"]:
        source = hit["_source"]
        result = {name: source.get(name) for name in RESULT_FIELDS}
        result["score"] = hit.get("_score")
        highlight = hit.get("highlight", {})
        result["highlight"] = {
            "name": (highlight.get("name") or [None])[0],
            "description": highlight.get("description", []),
        }
        # Sans texte cherché, pas de surlignage : on renvoie le début de la description
        if not result["highlight"]["description"] and source.get("description"):
            result["highlight"]["description"] = [source["description"][:200]]
        results.append(result)

    aggregations = es_response.get("aggregations", {})
    facets = {
        name: [
            {"value": bucket["key"], "count": bucket["doc_count"]}
            for bucket in aggregations.get(name, {}).get("values", {}).get("buckets", [])
        ]
        for name in FACETS
    }
    return {
        "total": es_response["hits"]["total"]["value"],
        "page": params.page,
        "size": params.size,
        "results": results,
        "facets": facets,
    }


# --- Autocomplétion (lot 9) ---

# Sous-champs search_as_you_type du nom (mapping : name.suggest) : débuts de mots, groupes de 2 et de 3 mots
SUGGEST_FIELDS = ["name.suggest", "name.suggest._2gram", "name.suggest._3gram"]
SUGGEST_RESULT_FIELDS = ("model_id", "name", "task", "downloads")


def build_suggest_body(q: str, size: int) -> dict:
    """Suggestions pendant la frappe : modèles dont le nom contient les mots tapés, le dernier pouvant être
    un début de mot ("bart lar" -> "bart-large-cnn"), les plus téléchargés d'abord."""
    return {
        "size": size,
        "_source": list(SUGGEST_RESULT_FIELDS),
        "query": popularity_boost(
            # bool_prefix : chaque mot tapé est cherché tel quel, sauf le dernier, cherché comme un début de mot ;
            # operator "and" : tous les mots tapés doivent se retrouver dans le nom
            {"multi_match": {"query": q.strip(), "type": "bool_prefix", "fields": SUGGEST_FIELDS, "operator": "and"}}
        ),
    }


def format_suggestions(es_response: dict) -> list[dict]:
    """Réponse d'Elasticsearch -> liste courte de modèles {model_id, name, task, downloads}."""
    return [
        {field: hit["_source"].get(field) for field in SUGGEST_RESULT_FIELDS} for hit in es_response["hits"]["hits"]
    ]


# --- Modèles similaires (lot 9) ---

SIMILAR_RESULT_FIELDS = ("model_id", "name", "task", "license", "downloads", "url")


def build_similar_body(index: str, model_id: str, size: int) -> dict:
    """Modèles dont le nom et la description ressemblent le plus à ceux de `model_id` (more_like_this).

    Elasticsearch choisit les mots les plus caractéristiques de la fiche de départ (fréquents dans cette fiche,
    rares dans l'index) et cherche les fiches qui en contiennent le plus. La fiche de départ est exclue.
    """
    return {
        "size": size,
        "_source": list(SIMILAR_RESULT_FIELDS),
        "query": {
            "more_like_this": {
                "fields": ["name", "description"],
                "like": [{"_index": index, "_id": model_id}],
                "min_term_freq": 1,  # un mot de la fiche de départ compte même s'il n'y apparaît qu'une fois…
                "min_doc_freq": 2,  # … s'il apparaît dans au moins 2 fiches (sinon il ne rapproche de rien)
                "max_query_terms": 25,  # les 25 mots les plus caractéristiques, au plus
                "minimum_should_match": "30%",  # un résultat doit en partager au moins 30 %
            }
        },
    }


def format_similar(es_response: dict) -> list[dict]:
    """Réponse d'Elasticsearch -> liste de modèles similaires, avec leur score de ressemblance."""
    return [
        {**{field: hit["_source"].get(field) for field in SIMILAR_RESULT_FIELDS}, "score": hit.get("_score")}
        for hit in es_response["hits"]["hits"]
    ]
