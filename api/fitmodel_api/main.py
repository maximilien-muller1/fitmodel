"""API FastAPI de Fitmodel : recherche dans l'index Elasticsearch `models` (lot 6), avec Redis (lot 7).

Lancement : `uv run uvicorn fitmodel_api.main:app --reload` (dossier api/), ou le service `api` de Docker Compose.
Documentation interactive générée par FastAPI : http://localhost:8000/docs
"""

import logging
import os
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

from elasticsearch import ApiError, Elasticsearch, NotFoundError
from elasticsearch import ConnectionError as ESConnectionError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from fitmodel_api.redis_store import RateLimiter, SearchCache, cache_key, connect_redis
from fitmodel_api.search import (
    MAX_RESULT_WINDOW,
    SearchParams,
    build_search_body,
    build_similar_body,
    build_suggest_body,
    format_response,
    format_similar,
    format_suggestions,
)

# Adresse d'Elasticsearch : localhost hors Docker, "elasticsearch" (nom du service) depuis Docker Compose
ES_URL = os.getenv("ES_URL", "http://localhost:9200")
ES_INDEX = os.getenv("ES_INDEX", "models")
# Adresse de Redis (lot 7) : localhost hors Docker, "redis" depuis Docker Compose
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
# Durée de vie d'une recherche en cache, en secondes : 10 minutes (justification : D25)
SEARCH_CACHE_TTL_SECONDS = int(os.getenv("SEARCH_CACHE_TTL_SECONDS", "600"))
# Nombre maximum de recherches par minute et par adresse IP (justification : D26)
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))

# Journal d'uvicorn : ses messages apparaissent dans `docker compose logs api`
logger = logging.getLogger("uvicorn.error")

app = FastAPI(
    title="Fitmodel API",
    description="Recherche de modèles d'IA générative open source, à partir des fiches Hugging Face.",
    version="0.1.0",
)


@app.exception_handler(ApiError)
def elasticsearch_error(_request, error: ApiError):
    """Erreur d'Elasticsearch qu'aucune route n'a traitée (requête refusée, surcharge…) : un message clair, pas une 500.

    502 (Bad Gateway) : notre API fonctionne, c'est le service qu'elle interroge qui a répondu une erreur.
    """
    logger.error("Erreur Elasticsearch : %s", error)
    return JSONResponse({"detail": f"Elasticsearch a répondu une erreur {error.status_code}"}, status_code=502)


# Un seul client pour toute l'application : il garde ses connexions ouvertes entre deux requêtes
_es = Elasticsearch(ES_URL, request_timeout=10)


def get_es() -> Elasticsearch:
    """Client Elasticsearch (dépendance FastAPI : remplacée par un faux client dans les tests)."""
    return _es


def get_index() -> str:
    """Nom de l'index cherché (remplacé par un index de test dans les tests d'intégration)."""
    return ES_INDEX


# Un seul client Redis pour toute l'application ; il ne se connecte qu'à la première commande,
# donc l'API démarre même si Redis n'est pas encore là
_redis = connect_redis(REDIS_URL)
_cache = SearchCache(_redis, ttl=SEARCH_CACHE_TTL_SECONDS)
_limiter = RateLimiter(_redis, per_minute=RATE_LIMIT_PER_MINUTE)


def get_cache() -> SearchCache:
    """Cache des recherches (dépendance FastAPI : remplacé par un cache sur un faux Redis dans les tests)."""
    return _cache


def get_limiter() -> RateLimiter:
    """Limite de requêtes par adresse IP (remplacée par une limite sur un faux Redis dans les tests)."""
    return _limiter


def missing_index(index: str) -> HTTPException:
    """Erreur 503 quand l'index n'existe pas : le plus souvent, la première collecte n'est pas terminée."""
    return HTTPException(
        503,
        f"l'index '{index}' n'existe pas encore. La première collecte dure environ 15 minutes "
        "(`docker compose ps -a` montre où elle en est) ; `docker compose up --no-deps indexer` le reconstruit.",
    )


# --- Format des réponses (affiché dans /docs) ---


class Highlight(BaseModel):
    name: str | None = None  # nom avec les mots cherchés entourés de <mark>
    description: list[str] = []  # extraits de la description, mots cherchés entourés de <mark>


class SearchResult(BaseModel):
    model_id: str
    author: str | None = None
    name: str | None = None
    task: str | None = None
    license: str | None = None
    languages: list[str] | None = None
    libraries: list[str] | None = None
    downloads: int | None = None
    likes: int | None = None
    params_billions: float | None = None
    last_modified: datetime | None = None
    url: str | None = None
    score: float | None = None  # pertinence (null si tri par un champ)
    highlight: Highlight


class FacetValue(BaseModel):
    value: str
    count: int


class SearchResponse(BaseModel):
    total: int  # nombre total de résultats (toutes pages)
    page: int
    size: int
    results: list[SearchResult]
    facets: dict[str, list[FacetValue]]  # compteurs par filtre : task, license, language, library, author


class Suggestion(BaseModel):
    model_id: str
    name: str | None = None
    task: str | None = None
    downloads: int | None = None


class SimilarModel(BaseModel):
    model_id: str
    name: str | None = None
    task: str | None = None
    license: str | None = None
    downloads: int | None = None
    url: str | None = None
    score: float | None = None  # ressemblance avec le modèle de départ (plus c'est haut, plus il ressemble)


class SimilarResponse(BaseModel):
    model_id: str  # le modèle de départ
    similar: list[SimilarModel]


class Sort(StrEnum):
    relevance = "relevance"
    downloads = "downloads"
    likes = "likes"
    last_modified = "last_modified"


# --- Routes ---


@app.get("/health")
def health(es: Annotated[Elasticsearch, Depends(get_es)], index: Annotated[str, Depends(get_index)]):
    """État de l'API et d'Elasticsearch : utile pour le healthcheck de Docker Compose."""
    try:
        count = es.count(index=index)["count"]
    except NotFoundError:
        raise missing_index(index) from None
    except (ESConnectionError, ApiError):
        raise HTTPException(503, "Elasticsearch ne répond pas") from None
    return {"status": "ok", "index": index, "documents": count}


@app.get("/search", response_model=SearchResponse)
def search(
    es: Annotated[Elasticsearch, Depends(get_es)],
    index: Annotated[str, Depends(get_index)],
    cache: Annotated[SearchCache, Depends(get_cache)],
    limiter: Annotated[RateLimiter, Depends(get_limiter)],
    request: Request,  # la requête HTTP reçue, pour connaître l'adresse IP du client
    http_response: Response,  # la réponse HTTP envoyée, pour y ajouter l'en-tête X-Cache
    q: Annotated[str | None, Query(max_length=200, description="Texte libre, cherché dans le nom et la description")] = None,
    task: Annotated[list[str], Query(description="Tâche(s), ex : summarization")] = [],  # noqa: B006
    license: Annotated[list[str], Query(description="Licence(s), ex : apache-2.0, mit, unknown")] = [],  # noqa: B006
    language: Annotated[list[str], Query(description="Langue(s) déclarée(s), ex : en, fr")] = [],  # noqa: B006
    library: Annotated[list[str], Query(description="Librairie(s), ex : transformers")] = [],  # noqa: B006
    author: Annotated[list[str], Query(description="Organisation(s), ex : Qwen")] = [],  # noqa: B006
    max_params: Annotated[float | None, Query(ge=0, description="Taille maximum, en milliards de paramètres")] = None,
    updated_after: Annotated[date | None, Query(description="Mis à jour depuis cette date (AAAA-MM-JJ)")] = None,
    sort: Sort = Sort.relevance,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 10,
):
    """Recherche plein texte avec filtres, tri, pagination, compteurs par filtre et surlignage.

    Plusieurs valeurs d'un même filtre se combinent en OU (`license=mit&license=apache-2.0`),
    des filtres différents en ET (`license=mit&task=summarization`).
    """
    # Limite de requêtes (lot 7) : au-delà de RATE_LIMIT_PER_MINUTE recherches dans la minute, erreur 429 ;
    # l'en-tête Retry-After dit dans combien de secondes réessayer
    allowed, retry_after = limiter.hit(request.client.host if request.client else "inconnu")
    if not allowed:
        raise HTTPException(
            429, f"Trop de requêtes : réessayer dans {retry_after} s", headers={"Retry-After": str(retry_after)}
        )
    if page * size > MAX_RESULT_WINDOW:
        raise HTTPException(422, f"Pagination limitée aux {MAX_RESULT_WINDOW} premiers résultats")
    params = SearchParams(
        q=q,
        filters={"task": task, "license": license, "language": language, "library": library, "author": author},
        max_params=max_params,
        updated_after=updated_after,
        sort=sort.value,
        page=page,
        size=size,
    )
    # Cache (lot 7) : une recherche déjà faite il y a moins de SEARCH_CACHE_TTL_SECONDS secondes est relue
    # dans Redis, sans interroger Elasticsearch. L'en-tête X-Cache dit d'où vient la réponse.
    key = cache_key(params)
    cached = cache.get(key)
    if cached is not None:
        http_response.headers["X-Cache"] = "HIT"
        return cached
    try:
        response = es.search(index=index, **build_search_body(params))
    except NotFoundError:
        raise missing_index(index) from None
    except ESConnectionError:
        raise HTTPException(503, "Elasticsearch ne répond pas") from None
    result = format_response(response.body, params)
    cache.set(key, result)
    http_response.headers["X-Cache"] = "MISS"
    return result


@app.get("/suggest", response_model=list[Suggestion])
def suggest(
    es: Annotated[Elasticsearch, Depends(get_es)],
    index: Annotated[str, Depends(get_index)],
    q: Annotated[str, Query(min_length=1, max_length=100, description="Début du nom d'un modèle, ex : bart lar")],
    size: Annotated[int, Query(ge=1, le=10)] = 5,
):
    """Autocomplétion (lot 9) : modèles dont le nom commence par le texte tapé, les plus téléchargés d'abord.

    Ni limite de requêtes ni cache ici : l'interface envoie une requête à chaque lettre tapée, et ces requêtes
    sont très légères (pas d'agrégation), Elasticsearch y répond en quelques millisecondes.
    """
    if not q.strip():
        return []
    try:
        response = es.search(index=index, **build_suggest_body(q, size))
    except NotFoundError:
        raise missing_index(index) from None
    except ESConnectionError:
        raise HTTPException(503, "Elasticsearch ne répond pas") from None
    return format_suggestions(response.body)


@app.get("/similar/{model_id:path}", response_model=SimilarResponse)
def similar(
    es: Annotated[Elasticsearch, Depends(get_es)],
    index: Annotated[str, Depends(get_index)],
    model_id: str,  # ":path" dans la route : model_id contient un « / », ex : facebook/bart-large-cnn
    size: Annotated[int, Query(ge=1, le=10)] = 5,
):
    """Modèles similaires (lot 9) : ceux dont le nom et la description ressemblent le plus au modèle donné."""
    try:
        # _id = model_id dans l'index (scripts/reindex.py) : on vérifie d'abord que le modèle existe
        if not es.exists(index=index, id=model_id):
            # exists répond aussi False quand l'index entier est absent : ne pas accuser le modèle à tort
            if not es.indices.exists(index=index):
                raise missing_index(index)
            raise HTTPException(404, f"Modèle inconnu : {model_id}")
        response = es.search(index=index, **build_similar_body(index, model_id, size))
    except NotFoundError:
        raise missing_index(index) from None
    except ESConnectionError:
        raise HTTPException(503, "Elasticsearch ne répond pas") from None
    return {"model_id": model_id, "similar": format_similar(response.body)}
