"""Réglages communs à tous les tests de l'API (pytest charge ce fichier automatiquement)."""

import fakeredis
import pytest

from fitmodel_api.main import app, get_cache
from fitmodel_api.redis_store import SearchCache


@pytest.fixture
def fake_redis():
    """Un faux Redis vide, en mémoire (fakeredis) : les tests ne touchent jamais le Redis de la machine."""
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture(autouse=True)
def fake_cache(fake_redis):
    """Chaque test a son propre cache vide : une réponse mise en cache par un test ne fausse pas le suivant."""
    cache = SearchCache(fake_redis, ttl=600)
    app.dependency_overrides[get_cache] = lambda: cache
    yield cache
    app.dependency_overrides.pop(get_cache, None)
