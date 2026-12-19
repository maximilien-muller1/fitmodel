"""Tests de /search sur un vrai Elasticsearch, avec le vrai mapping et les 5 documents d'exemple.

Index de test séparé (`models_test`), recréé pour ces tests puis supprimé. Sans Elasticsearch joignable, ces
tests sont ignorés (skip) : `docker compose up -d elasticsearch` avant `uv run pytest` pour les lancer en local.
Dans la CI, le job `api` démarre un Elasticsearch.
"""

import importlib.util
import json
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch, helpers
from fastapi.testclient import TestClient

from fitmodel_api.main import ES_URL, app, get_es, get_index

ROOT = Path(__file__).parents[2]
INDEX = "models_test"


def load_reindex_module():
    """Charge scripts/reindex.py pour réutiliser son mapping : les tests utilisent exactement le même."""
    spec = importlib.util.spec_from_file_location("reindex", ROOT / "scripts" / "reindex.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_examples():
    docs = json.loads((ROOT / "scripts" / "exemples_clean.json").read_text(encoding="utf-8"))
    for doc in docs:
        # Les dates peuvent être au format étendu de MongoDB ({"$date": "…"}) ou en texte ISO
        if isinstance(doc.get("last_modified"), dict):
            doc["last_modified"] = doc["last_modified"]["$date"]
    return docs


@pytest.fixture(scope="module")
def client():
    es = Elasticsearch(ES_URL, request_timeout=10)
    if not es.ping():
        pytest.skip("Elasticsearch n'est pas joignable (lancer `docker compose up -d elasticsearch`)")
    reindex = load_reindex_module()
    es.indices.delete(index=INDEX, ignore_unavailable=True)
    es.indices.create(index=INDEX, settings=reindex.SETTINGS, mappings=reindex.MAPPINGS)
    actions = (
        {"_index": INDEX, "_id": doc["model_id"], "_source": reindex.to_es_document(doc)} for doc in load_examples()
    )
    helpers.bulk(es, actions, refresh=True)

    app.dependency_overrides[get_es] = lambda: es
    app.dependency_overrides[get_index] = lambda: INDEX
    yield TestClient(app)
    app.dependency_overrides.clear()
    es.indices.delete(index=INDEX, ignore_unavailable=True)
    es.close()


def ids(response):
    return [r["model_id"] for r in response.json()["results"]]


def test_tous_les_modeles(client):
    response = client.get("/search")
    assert response.status_code == 200
    assert response.json()["total"] == 5


def test_recherche_plein_texte_avec_analyzer_anglais(client):
    # « summarizing » trouve « summarization » (même racine « summar »), surligné dans la description
    response = client.get("/search", params={"q": "summarizing"})
    assert ids(response) == ["facebook/bart-large-cnn"]
    assert "<mark>summarization</mark>" in " ".join(response.json()["results"][0]["highlight"]["description"])


def test_le_nom_compte_plus_que_la_description(client):
    response = client.get("/search", params={"q": "bart"})
    assert ids(response)[0] == "facebook/bart-large-cnn"
    assert response.json()["results"][0]["highlight"]["name"] == "<mark>bart</mark>-large-cnn"


def test_filtre_licence_et_compteurs(client):
    body = client.get("/search", params={"license": "mit"}).json()
    assert body["total"] == 2
    assert all(r["license"] == "mit" for r in body["results"])
    # Compteur des licences : calculé sans le filtre de licence -> toutes les licences restent visibles
    licenses = {f["value"]: f["count"] for f in body["facets"]["license"]}
    assert licenses == {"mit": 2, "apache-2.0": 1, "cc-by-4.0": 1, "other": 1}
    # Compteur des tâches : calculé avec le filtre de licence -> seulement les 2 modèles mit
    assert sum(f["count"] for f in body["facets"]["task"]) == 2


def test_plusieurs_licences_en_ou(client):
    body = client.get("/search", params=[("license", "mit"), ("license", "apache-2.0")]).json()
    assert body["total"] == 3


def test_taille_maximum_exclut_les_tailles_inconnues(client):
    body = client.get("/search", params={"max_params": 1}).json()
    # Qwen3-8B (8 milliards) est exclu, tout comme le modèle nvidia dont la taille est inconnue
    assert sorted(r["model_id"] for r in body["results"]) == [
        "deepset/tinyroberta-squad2",
        "facebook/bart-large-cnn",
        "papluca/xlm-roberta-base-language-detection",
    ]


def test_tri_par_telechargements(client):
    response = client.get("/search", params={"sort": "downloads"})
    downloads = [r["downloads"] for r in response.json()["results"]]
    assert downloads == sorted(downloads, reverse=True)
    assert ids(response)[0] == "Qwen/Qwen3-8B"


def test_mis_a_jour_depuis(client):
    body = client.get("/search", params={"updated_after": "2025-01-01"}).json()
    assert [r["model_id"] for r in body["results"]] == ["Qwen/Qwen3-8B"]


def test_pagination(client):
    page1 = ids(client.get("/search", params={"sort": "downloads", "size": 2, "page": 1}))
    page3 = ids(client.get("/search", params={"sort": "downloads", "size": 2, "page": 3}))
    assert len(page1) == 2 and len(page3) == 1
    assert not set(page1) & set(page3)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "index": INDEX, "documents": 5}


# --- Fonctionnalités avancées d'Elasticsearch (lot 9) ---


def test_une_faute_de_frappe_trouve_quand_meme(client):
    # « sumarization », un seul m : 2 fautes permises au-delà de 8 lettres
    assert "facebook/bart-large-cnn" in ids(client.get("/search", params={"q": "sumarization"}))


def test_aucune_faute_permise_sur_un_mot_court(client):
    # « qwem » (4 lettres) ne doit pas trouver « qwen » : sous 5 lettres, une faute changerait de modèle
    assert client.get("/search", params={"q": "qwem"}).json()["total"] == 0


def test_sans_texte_les_plus_telecharges_d_abord(client):
    # Sans texte, tous les modèles ont la même pertinence : le bonus de popularité les départage
    assert ids(client.get("/search"))[0] == "Qwen/Qwen3-8B"  # 5,3 millions de téléchargements


def test_autocompletion(client):
    assert client.get("/suggest", params={"q": "bar"}).json()[0]["model_id"] == "facebook/bart-large-cnn"
    assert client.get("/suggest", params={"q": "qwen3 8"}).json()[0]["model_id"] == "Qwen/Qwen3-8B"


def test_modeles_similaires(client):
    response = client.get("/similar/facebook/bart-large-cnn")
    assert response.status_code == 200
    # le modèle de départ n'est jamais dans ses propres « similaires »
    assert "facebook/bart-large-cnn" not in [m["model_id"] for m in response.json()["similar"]]
    assert client.get("/similar/organisation/inconnu").status_code == 404
