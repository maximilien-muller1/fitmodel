"""Appels à l'API de Fitmodel. L'interface ne parle qu'à l'API : jamais à Elasticsearch, MongoDB ou Redis.

Toute erreur (API arrêtée, trop de requêtes, index absent…) devient une ApiProblem, dont le message est écrit
pour être affiché tel quel au visiteur.
"""

import os
from urllib.parse import quote

import requests

# Adresse de l'API : localhost hors Docker, "api" (nom du service) depuis Docker Compose
API_URL = os.getenv("API_URL", "http://localhost:8000")
# Au-delà de 10 secondes sans réponse, on affiche une erreur plutôt que de laisser la page tourner
TIMEOUT_SECONDS = 10


class ApiProblem(Exception):
    """L'API n'a pas donné de réponse utilisable ; le message explique pourquoi."""


def get(path, params=None):
    """GET sur l'API : renvoie le JSON de la réponse, ou lève ApiProblem."""
    try:
        # requests répète un paramètre dont la valeur est une liste : license=["mit", "gemma"]
        # -> ?license=mit&license=gemma, ce qu'attend l'API ; une valeur None ou une liste vide n'est pas envoyée
        response = requests.get(API_URL + path, params=params, timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        raise ApiProblem("L'API ne répond pas. Vérifier qu'elle est démarrée : `docker compose ps`.") from None
    if response.status_code == 429:
        # Limite de requêtes de l'API (lot 7) : Retry-After = nombre de secondes à attendre
        wait = response.headers.get("Retry-After", "60")
        raise ApiProblem(f"Trop de recherches en peu de temps. Réessayer dans {wait} secondes.")
    if response.status_code == 503:
        # L'API est là, mais pas l'index (collecte pas encore terminée) ou pas Elasticsearch : elle dit lequel
        raise ApiProblem(f"La recherche n'est pas encore disponible : {error_detail(response)}")
    if not response.ok:
        raise ApiProblem(f"L'API a répondu une erreur {response.status_code} : {error_detail(response)}")
    return response.json()


def error_detail(response):
    """Le message d'erreur de FastAPI ({"detail": "…"}), ou un texte par défaut s'il n'est pas lisible."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return detail if isinstance(detail, str) else "pas de détail"


def search(params):
    """Résultats, total et compteurs (`GET /search`)."""
    return get("/search", params)


def similar(model_id):
    """Modèles qui ressemblent à `model_id` (`GET /similar/{model_id}`, lot 9)."""
    # quote : protège les caractères spéciaux de l'identifiant, sauf le « / » entre l'organisation et le nom
    return get(f"/similar/{quote(model_id, safe='/')}")["similar"]
