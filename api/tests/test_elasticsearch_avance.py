"""Tests des fonctionnalités avancées d'Elasticsearch (lot 9) : requêtes construites et routes, sans Elasticsearch.

Les mêmes fonctionnalités sont testées sur un vrai Elasticsearch dans test_integration.py.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from fitmodel_api.main import app, get_es
from fitmodel_api.search import (
    POPULARITY_WEIGHT,
    SUGGEST_FIELDS,
    SearchParams,
    build_search_body,
    build_similar_body,
    build_suggest_body,
    text_query,
)

# --- Requêtes construites ---


def test_fautes_de_frappe_tolerees_a_partir_de_5_lettres():
    multi_match = text_query("sumarization")["multi_match"]
    assert multi_match["fuzziness"] == "AUTO:5,8"  # 0 faute sous 5 lettres, 1 de 5 à 7, 2 au-delà
    assert multi_match["prefix_length"] == 1  # la première lettre doit être juste


def test_bonus_de_popularite_multiplie_la_pertinence():
    function_score = build_search_body(SearchParams(q="bart"))["query"]["function_score"]
    # score = pertinence × (1 + 0,1 × log10(1 + téléchargements))
    assert function_score["score_mode"] == "sum"
    assert function_score["boost_mode"] == "multiply"
    constant, popularity = function_score["functions"]
    assert constant == {"weight": 1}
    assert popularity["field_value_factor"] == {"field": "downloads", "modifier": "log1p", "missing": 0}
    assert popularity["weight"] == POPULARITY_WEIGHT == 0.1


def test_autocompletion_par_debut_de_mot():
    query = build_suggest_body("  bart lar ", 5)["query"]["function_score"]["query"]
    assert query == {"multi_match": {"query": "bart lar", "type": "bool_prefix", "fields": SUGGEST_FIELDS, "operator": "and"}}


def test_modeles_similaires_more_like_this():
    more_like_this = build_similar_body("models", "facebook/bart-large-cnn", 5)["query"]["more_like_this"]
    assert more_like_this["like"] == [{"_index": "models", "_id": "facebook/bart-large-cnn"}]
    assert more_like_this["fields"] == ["name", "description"]


# --- Routes, avec un faux Elasticsearch ---


class FakeResponse:
    def __init__(self, body):
        self.body = body


class FakeES:
    """Faux Elasticsearch : un seul modèle connu, et une réponse de recherche fixe."""

    known = {"facebook/bart-large-cnn"}

    def __init__(self, index_exists=True):
        self.indices = SimpleNamespace(exists=lambda index: index_exists)

    def exists(self, index, id):
        return id in self.known

    def search(self, index, **body):
        hit = {"_score": 2.5, "_source": {"model_id": "facebook/bart-large-xsum", "name": "bart-large-xsum"}}
        return FakeResponse({"hits": {"total": {"value": 1}, "hits": [hit]}})


@pytest.fixture
def client():
    app.dependency_overrides[get_es] = lambda: FakeES()
    yield TestClient(app)
    app.dependency_overrides.pop(get_es, None)


@pytest.mark.parametrize("params", [{}, {"q": ""}, {"q": "bart", "size": 11}, {"q": "x" * 101}])
def test_suggest_parametres_invalides(client, params):
    assert client.get("/suggest", params=params).status_code == 422


def test_suggest_espaces_seuls_aucune_suggestion(client):
    assert client.get("/suggest", params={"q": "   "}).json() == []


def test_suggest_format(client):
    assert client.get("/suggest", params={"q": "bart"}).json() == [
        {"model_id": "facebook/bart-large-xsum", "name": "bart-large-xsum", "task": None, "downloads": None}
    ]


def test_similar_modele_inconnu_404(client):
    response = client.get("/similar/organisation/inconnu")
    assert response.status_code == 404
    assert "organisation/inconnu" in response.json()["detail"]


def test_similar_index_absent_503(client):
    app.dependency_overrides[get_es] = lambda: FakeES(index_exists=False)
    response = client.get("/similar/organisation/inconnu")
    assert response.status_code == 503
    assert "indexer" in response.json()["detail"]


def test_similar_model_id_avec_une_barre(client):
    # model_id contient « / » : la route le prend en entier (":path")
    response = client.get("/similar/facebook/bart-large-cnn")
    assert response.status_code == 200
    assert response.json()["model_id"] == "facebook/bart-large-cnn"
    assert response.json()["similar"][0]["model_id"] == "facebook/bart-large-xsum"
