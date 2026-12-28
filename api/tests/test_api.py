"""Tests des routes FastAPI avec un faux client Elasticsearch : validation des paramètres et erreurs."""

import pytest
from elastic_transport import ApiResponseMeta, HttpHeaders, NodeConfig
from elasticsearch import BadRequestError, NotFoundError
from elasticsearch import ConnectionError as ESConnectionError
from fastapi.testclient import TestClient

from fitmodel_api.main import app, get_es


class FakeResponse:
    def __init__(self, body):
        self.body = body


class FakeES:
    """Remplace le client Elasticsearch : garde la dernière requête reçue et renvoie une réponse vide."""

    def __init__(self, error=None):
        self.error = error
        self.last_search = None

    def search(self, index, **body):
        if self.error:
            raise self.error
        self.last_search = {"index": index, **body}
        return FakeResponse({"hits": {"total": {"value": 0}, "hits": []}, "aggregations": {}})

    def count(self, index):
        if self.error:
            raise self.error
        return {"count": 5}


@pytest.fixture
def fake_es():
    es = FakeES()
    app.dependency_overrides[get_es] = lambda: es
    yield es
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


def test_search_transmet_les_parametres(client, fake_es):
    response = client.get("/search", params={"q": "chat", "license": ["mit", "apache-2.0"], "page": 2, "size": 5})
    assert response.status_code == 200
    assert response.json() == {
        "total": 0,
        "page": 2,
        "size": 5,
        "results": [],
        "facets": {"task": [], "license": [], "language": [], "library": [], "author": []},
    }
    sent = fake_es.last_search
    assert sent["index"] == "models"
    assert sent["from_"] == 5
    assert {"terms": {"license": ["mit", "apache-2.0"]}} in sent["post_filter"]["bool"]["filter"]


@pytest.mark.parametrize(
    "params",
    [
        {"size": 100},  # au plus 50 résultats par page
        {"page": 0},
        {"max_params": -1},
        {"sort": "prix"},  # tri inconnu
        {"updated_after": "hier"},  # pas une date
        {"page": 500, "size": 50},  # au-delà des 10 000 premiers résultats
    ],
)
def test_parametres_invalides_refuses(client, fake_es, params):
    assert client.get("/search", params=params).status_code == 422
    assert fake_es.last_search is None  # Elasticsearch n'est pas interrogé


def test_index_absent_503(client):
    app.dependency_overrides[get_es] = lambda: FakeES(error=NotFoundError("index_not_found", None, {}))
    response = client.get("/search")
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert "reindex" in response.json()["detail"]


def test_elasticsearch_injoignable_503(client):
    app.dependency_overrides[get_es] = lambda: FakeES(error=ESConnectionError("refused"))
    response = client.get("/search")
    app.dependency_overrides.clear()
    assert response.status_code == 503


def test_autre_erreur_elasticsearch_502(client):
    # Une requête refusée par Elasticsearch (400) : message clair, au lieu d'une erreur 500 sans explication
    meta = ApiResponseMeta(400, "1.1", HttpHeaders(), 0.0, NodeConfig("http", "localhost", 9200))
    app.dependency_overrides[get_es] = lambda: FakeES(error=BadRequestError("parsing_exception", meta, {}))
    response = client.get("/search")
    app.dependency_overrides.clear()
    assert response.status_code == 502
    assert response.json() == {"detail": "Elasticsearch a répondu une erreur 400"}


def test_health(client, fake_es):
    assert client.get("/health").json() == {"status": "ok", "index": "models", "documents": 5}
