"""Tests de Redis côté API (lot 7) : cache des recherches, limite de requêtes, vidage du cache à la réindexation.

Tout passe par un faux Redis en mémoire (fakeredis, voir conftest.py) et un faux Elasticsearch : aucun service
à lancer. Le comportement « Redis en panne » est simulé par un faux serveur qui refuse les connexions.
"""

import importlib.util
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient

from fitmodel_api.main import app, get_cache, get_es, get_limiter
from fitmodel_api.redis_store import CACHE_PREFIX, RateLimiter, SearchCache

ROOT = Path(__file__).parents[2]


class FakeResponse:
    def __init__(self, body):
        self.body = body


class CountingES:
    """Faux Elasticsearch qui compte les recherches reçues : un HIT du cache ne doit pas l'appeler."""

    def __init__(self):
        self.calls = 0

    def search(self, index, **body):
        self.calls += 1
        return FakeResponse({"hits": {"total": {"value": 0}, "hits": []}, "aggregations": {}})


@pytest.fixture
def es():
    fake = CountingES()
    app.dependency_overrides[get_es] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_es, None)


@pytest.fixture
def client():
    return TestClient(app)


def broken_redis():
    """Un faux Redis en panne : toute commande lève une erreur de connexion."""
    server = fakeredis.FakeServer()
    server.connected = False
    return fakeredis.FakeRedis(server=server, decode_responses=True)


# --- Cache des recherches ---


def test_la_meme_recherche_est_servie_par_le_cache(client, es):
    first = client.get("/search", params={"q": "summarization"})
    second = client.get("/search", params={"q": "summarization"})
    assert first.headers["X-Cache"] == "MISS"
    assert second.headers["X-Cache"] == "HIT"
    assert second.json() == first.json()
    assert es.calls == 1  # Elasticsearch n'a été interrogé qu'une fois


def test_la_cle_ignore_l_ordre_des_filtres_et_les_majuscules_du_texte(client, es):
    client.get("/search", params={"q": "BART", "license": ["mit", "apache-2.0"]})
    second = client.get("/search", params={"q": " bart ", "license": ["apache-2.0", "mit"]})
    assert second.headers["X-Cache"] == "HIT"
    assert es.calls == 1


def test_des_filtres_differents_donnent_des_cles_differentes(client, es):
    # Les licences sont des keyword : « MIT » et « mit » ne filtrent pas les mêmes documents
    client.get("/search", params={"license": "mit"})
    second = client.get("/search", params={"license": "MIT"})
    assert second.headers["X-Cache"] == "MISS"
    assert es.calls == 2


def test_une_recherche_en_cache_expire_apres_le_ttl(client, es, fake_redis):
    client.get("/search", params={"q": "summarization"})
    keys = list(fake_redis.scan_iter(match=CACHE_PREFIX + "*"))
    assert len(keys) == 1
    assert 0 < fake_redis.ttl(keys[0]) <= 600  # Redis l'effacera tout seul au bout de 10 minutes


def test_redis_en_panne_la_recherche_repond_quand_meme(client, es):
    redis_down = broken_redis()
    app.dependency_overrides[get_cache] = lambda: SearchCache(redis_down, ttl=600)
    app.dependency_overrides[get_limiter] = lambda: RateLimiter(redis_down, per_minute=60)
    responses = [client.get("/search", params={"q": "summarization"}) for _ in range(2)]
    assert [r.status_code for r in responses] == [200, 200]
    assert [r.headers["X-Cache"] for r in responses] == ["MISS", "MISS"]
    assert es.calls == 2  # sans cache, chaque recherche interroge Elasticsearch


# --- Limite du nombre de requêtes ---


def test_au_dela_de_la_limite_erreur_429(client, es, fake_redis):
    app.dependency_overrides[get_limiter] = lambda: RateLimiter(fake_redis, per_minute=3)
    codes = [client.get("/search", params={"q": f"modele {i}"}).status_code for i in range(4)]
    assert codes == [200, 200, 200, 429]
    refused = client.get("/search")
    assert refused.status_code == 429
    assert 1 <= int(refused.headers["Retry-After"]) <= 60


def test_chaque_adresse_ip_a_son_propre_compteur(fake_redis):
    limiter = RateLimiter(fake_redis, per_minute=2)
    assert [limiter.hit("10.0.0.1")[0] for _ in range(3)] == [True, True, False]
    assert limiter.hit("10.0.0.2")[0] is True  # une autre adresse n'est pas bloquée


def test_sans_redis_pas_de_limite():
    limiter = RateLimiter(broken_redis(), per_minute=1)
    assert all(limiter.hit("10.0.0.1")[0] for _ in range(5))


# --- Vidage du cache à la réindexation (scripts/reindex.py) ---


def load_reindex_module():
    """Charge scripts/reindex.py, comme les tests d'intégration."""
    spec = importlib.util.spec_from_file_location("reindex", ROOT / "scripts" / "reindex.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_la_reindexation_efface_seulement_les_recherches_en_cache(fake_redis):
    reindex = load_reindex_module()
    fake_redis.set(CACHE_PREFIX + "a", "{}")
    fake_redis.set(CACHE_PREFIX + "b", "{}")
    fake_redis.hset("fitmodel:last_modified", "facebook/bart-large-cnn", "2024-02-13T18:02:05")  # lot 4
    assert reindex.clear_search_cache(fake_redis) == 2
    assert list(fake_redis.scan_iter(match=CACHE_PREFIX + "*")) == []
    assert fake_redis.exists("fitmodel:last_modified")  # la mémoire de la collecte n'est pas touchée


def test_la_reindexation_sans_redis_ne_plante_pas():
    assert load_reindex_module().clear_search_cache(broken_redis()) is None
