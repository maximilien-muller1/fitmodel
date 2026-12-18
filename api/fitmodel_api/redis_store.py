"""Redis côté API (lot 7) : cache des recherches et limite du nombre de requêtes par adresse IP.

Redis accélère l'API mais n'est jamais indispensable : s'il ne répond pas, la recherche continue sans cache
et sans limite (on préfère une API un peu plus lente à une API en panne). Chaque erreur est journalisée.
"""

import hashlib
import json
import logging
import time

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


class RateLimiter:
    """Au plus `per_minute` recherches par minute et par adresse IP (fenêtre fixe d'une minute).

    Un compteur Redis par adresse et par minute : `fitmodel:ratelimit:<ip>:<numéro de la minute>`.
    INCR l'augmente de 1 (et le crée à 1 s'il n'existe pas) ; EXPIRE l'efface au bout d'une minute.
    """

    def __init__(self, client, per_minute):
        self.client = client
        self.per_minute = per_minute

    def hit(self, client_id):
        """Compte une requête de `client_id`. Renvoie (requête acceptée ?, secondes avant la minute suivante)."""
        now = time.time()
        minute = int(now // 60)  # numéro de la minute en cours depuis 1970 : change toutes les 60 secondes
        retry_after = 60 - int(now % 60)
        key = f"{RATE_LIMIT_PREFIX}{client_id}:{minute}"
        try:
            # pipeline : INCR et EXPIRE partent ensemble, en un seul aller-retour vers Redis
            pipe = self.client.pipeline()
            pipe.incr(key)
            pipe.expire(key, 60)
            count, _ = pipe.execute()
        except redis.RedisError as error:
            # Sans Redis, pas de limite : on préfère servir la recherche plutôt que la refuser
            logger.warning("Limite de requêtes indisponible (%s) : requête acceptée", error)
            return True, 0
        return count <= self.per_minute, retry_after
