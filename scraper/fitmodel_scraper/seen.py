"""Mémoire des modèles déjà collectés, gardée dans Redis (collecte incrémentale, lot 4).

Un hash Redis associe chaque model_id à la date de dernière mise à jour lue sur Hugging Face :
    fitmodel:last_modified -> {"facebook/bart-large-cnn": "2024-02-13T18:02:05", ...}
À la collecte suivante, une fiche dont la date n'a pas changé n'est pas retéléchargée.

Redis n'est qu'une mémoire de travail : s'il est arrêté ou vidé, on retélécharge tout, sans doublon grâce
à l'upsert sur model_id dans MongoDB. La collecte est alors plus longue, mais jamais fausse.
"""

import logging

import redis

logger = logging.getLogger(__name__)

# Nom du hash Redis, préfixé par "fitmodel:" pour ne pas se mélanger aux autres clés (cache de l'API, lot 7)
KEY = "fitmodel:last_modified"


class SeenModels:
    """Lit et écrit les dates de mise à jour déjà vues, et continue sans Redis s'il ne répond pas."""

    def __init__(self, redis_url=None, client=None):
        # client : les tests fournissent un faux Redis en mémoire (fakeredis) ; sinon, connexion à redis_url.
        # Délais courts : si Redis ne répond pas, on le sait en 2 secondes au lieu de bloquer la collecte
        self.client = client or redis.Redis.from_url(
            redis_url, socket_connect_timeout=2, socket_timeout=2, decode_responses=True
        )
        self.available = self._ping()

    def _ping(self):
        try:
            self.client.ping()
            return True
        except redis.RedisError as error:
            logger.warning("Redis indisponible (%s) : collecte complète, sans mémoire des modèles vus", error)
            return False

    def unchanged(self, cards):
        """Parmi les cartes d'une page de liste ({model_id: last_modified}), renvoie les model_id
        dont la date de mise à jour est déjà connue : leur fiche n'a pas changé depuis la dernière collecte."""
        if not self.available or not cards:
            return set()
        model_ids = list(cards)
        try:
            # HMGET : les dates connues de toute la page en une seule requête Redis
            known_dates = self.client.hmget(KEY, model_ids)
        except redis.RedisError as error:
            self._lost(error)
            return set()
        return {
            model_id
            for model_id, known in zip(model_ids, known_dates, strict=True)
            if known is not None and known == cards[model_id]
        }

    def remember(self, model_id, last_modified):
        """Enregistre la date d'un modèle qui vient d'être écrit dans MongoDB."""
        if not self.available or not last_modified:
            return
        try:
            self.client.hset(KEY, model_id, last_modified)
        except redis.RedisError as error:
            self._lost(error)

    def _lost(self, error):
        # Redis est tombé pendant la collecte : on continue sans lui (les fiches suivantes seront téléchargées)
        logger.warning("Redis ne répond plus (%s) : suite de la collecte sans mémoire des modèles vus", error)
        self.available = False
