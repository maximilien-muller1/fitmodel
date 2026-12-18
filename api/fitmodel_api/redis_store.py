"""Redis côté API (lot 7) : cache des recherches et limite du nombre de requêtes par adresse IP.

Redis accélère l'API mais n'est jamais indispensable : s'il ne répond pas, la recherche continue sans cache
et sans limite (on préfère une API un peu plus lente à une API en panne). Chaque erreur est journalisée.
"""

import hashlib
import json
import logging

import redis

logger = logging.getLogger(__name__)

# Préfixe des clés de cache : `scripts/reindex.py` efface toutes les clés qui commencent ainsi
CACHE_PREFIX = "fitmodel:search:"
RATE_LIMIT_PREFIX = "fitmodel:ratelimit:"


def connect_redis(url):
    """Client Redis avec des délais courts : un Redis absent est détecté vite, la recherche n'attend pas."""
    return redis.Redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)


def cache_key(params):
    """Clé de cache d'une recherche : la même pour deux requêtes qui donnent forcément la même réponse.

    On normalise avant de calculer la clé : texte sans espaces autour et en minuscules (l'analyzer met tout
    en minuscules), valeurs d'un filtre triées (`license=mit&license=apache-2.0` = l'ordre inverse).
    Les valeurs des filtres gardent leur casse : ce sont des champs keyword, « MIT » n'est pas « mit ».
    """
    normalized = {
        "q": (params.q or "").strip().lower(),
        "filters": {name: sorted(values) for name, values in sorted(params.filters.items()) if values},
        "max_params": params.max_params,
        "updated_after": params.updated_after.isoformat() if params.updated_after else None,
        "sort": params.sort,
        "page": params.page,
        "size": params.size,
    }
    # Empreinte SHA-256 : une clé de longueur fixe, sans caractère spécial, quel que soit le texte cherché
    digest = hashlib.sha256(json.dumps(normalized, sort_keys=True).encode("utf-8")).hexdigest()
    return CACHE_PREFIX + digest


class SearchCache:
    """Réponses de /search gardées dans Redis pendant `ttl` secondes."""

    def __init__(self, client, ttl):
        self.client = client
        self.ttl = ttl

    def get(self, key):
        """La réponse déjà calculée pour cette recherche, ou None (absente, expirée, ou Redis injoignable)."""
        try:
            cached = self.client.get(key)
        except redis.RedisError as error:
            logger.warning("Cache Redis indisponible (%s) : recherche sans cache", error)
            return None
        return json.loads(cached) if cached else None

    def set(self, key, response):
        """Garde la réponse ; SET avec EX : Redis l'efface tout seul au bout de `ttl` secondes."""
        try:
            self.client.set(key, json.dumps(response), ex=self.ttl)
        except redis.RedisError as error:
            logger.warning("Cache Redis indisponible (%s) : réponse non mise en cache", error)
