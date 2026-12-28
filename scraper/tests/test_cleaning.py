"""Tests du nettoyage (lot 3) : règles une par une, puis une vraie fiche de bout en bout jusqu'à `clean`."""

from datetime import UTC, datetime

import pytest
from scrapy.http import HtmlResponse
from tests.test_spider import MODEL_URL, make_spider, read_page

from fitmodel_scraper import clean
from fitmodel_scraper.cleaning import (
    clean_description,
    clean_document,
    clean_list,
    is_model,
    normalize_license,
    parse_count,
    parse_date,
    parse_params,
    split_model_id,
)
from fitmodel_scraper.storage import CLEAN, RAW

# --- Nombres ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,020,740", 1020740),  # séparateurs de milliers
        ("1.65k", 1650),  # abréviation des likes
        ("2.3M", 2_300_000),
        ("12", 12),
        (" 7 ", 7),
        ("", None),
        (None, None),
        ("beaucoup", None),  # illisible : absent plutôt qu'inventé
        ("1.2.3", None),
    ],
)
def test_parse_count(text, expected):
    assert parse_count(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0.4B params", 0.4),
        ("8.03B params", 8.03),
        ("137M params", 0.137),
        ("1.2T params", 1200),
        ("560k params", 0.00056),
        ("Safetensors", None),
        (None, None),
    ],
)
def test_parse_params(text, expected):
    assert parse_params(text) == pytest.approx(expected) if expected is not None else parse_params(text) is None


# --- Dates ---


def test_parse_date_sans_fuseau_est_en_utc():
    assert parse_date("2024-02-13T18:02:05") == datetime(2024, 2, 13, 18, 2, 5, tzinfo=UTC)


def test_parse_date_convertit_les_fuseaux_en_utc():
    assert parse_date("2024-02-13T20:02:05+02:00") == datetime(2024, 2, 13, 18, 2, 5, tzinfo=UTC)
    assert parse_date("2024-02-13T18:02:05Z") == datetime(2024, 2, 13, 18, 2, 5, tzinfo=UTC)


@pytest.mark.parametrize("text", [None, "", "Feb 13, 2024"])
def test_parse_date_illisible(text):
    assert parse_date(text) is None


# --- Licences et listes ---


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["mit"], "mit"),
        (["MIT"], "mit"),
        (["Apache 2.0"], "apache-2.0"),
        (["apache-2.0"], "apache-2.0"),
        (["apache2"], "apache-2.0"),
        ([" llama3.1 "], "llama3.1"),  # licence propre à un modèle : gardée telle quelle, en minuscules
        (["other"], "other"),
        ([], "unknown"),
        (None, "unknown"),
        (["  "], "unknown"),
    ],
)
def test_normalize_license(values, expected):
    assert normalize_license(values) == expected


def test_clean_list():
    assert clean_list([" en", "EN", "fr", "", "en"], lower=True) == ["en", "fr"]
    assert clean_list(["LiquidAI/ifstruct-v1.0"]) == ["LiquidAI/ifstruct-v1.0"]
    assert clean_list(None) == []


def test_split_model_id():
    assert split_model_id("facebook/bart-large-cnn") == ("facebook", "bart-large-cnn")
    assert split_model_id("gpt2") == (None, "gpt2")


# --- Texte de la fiche ---


def test_description_sans_blocs_de_code():
    html = (
        "<h1>BART</h1><p>A model for <strong>summarization</strong>.</p>"
        "<pre><code>from transformers import pipeline</code></pre><p>Use it wisely.</p>"
    )
    assert clean_description(html) == "BART A model for summarization. Use it wisely."


def test_description_sans_markdown_restant():
    texte = "## Usage\n```python\nimport torch\n```\nSee **the** [paper](https://arxiv.org/abs/1)."
    assert clean_description(None, texte) == "Usage See the paper."


def test_description_vide():
    assert clean_description("", "") is None
    assert clean_description(None, None) is None


# --- Document complet ---


def raw_de_la_fiche_enregistree():
    """Le document `raw` que produit le spider sur la vraie fiche enregistrée de bart-large-cnn."""
    spider = make_spider()
    response = HtmlResponse(url=MODEL_URL, body=read_page("fiche_bart-large-cnn.html").encode(), encoding="utf-8")
    return next(
        spider.parse_model(response, task="summarization", list_card_texts=[], last_modified="2024-02-13T18:02:05")
    )


def test_clean_document_de_la_fiche_bart():
    doc = clean_document(raw_de_la_fiche_enregistree())
    assert doc["model_id"] == "facebook/bart-large-cnn"
    assert (doc["author"], doc["name"]) == ("facebook", "bart-large-cnn")
    assert doc["task"] == "summarization"
    assert doc["license"] == "mit"
    assert doc["languages"] == ["en"]
    assert doc["datasets"] == ["abisee/cnn_dailymail"]
    assert doc["downloads"] == 1020740
    assert doc["likes"] == 1650
    assert doc["params_billions"] == 0.4
    assert doc["last_modified"] == datetime(2024, 2, 13, 18, 2, 5, tzinfo=UTC)
    assert "BART" in doc["description"]
    assert doc["missing_fields"] == []


def test_clean_document_marque_les_champs_absents():
    raw = {"model_id": "org/modele", "url": "https://huggingface.co/org/modele", "task": "text-generation"}
    doc = clean_document(raw)
    assert doc["license"] == "unknown"
    for field in ("downloads", "likes", "params_billions", "last_modified", "description"):
        assert field not in doc  # absent, pas inventé
    assert doc["missing_fields"] == ["downloads", "likes", "params_billions", "last_modified", "description", "license"]


def test_la_tache_declaree_par_la_fiche_passe_avant_celle_de_la_liste():
    raw = {"model_id": "org/m", "url": "u", "task": "summarization", "tags": {"pipeline_tag": ["text-generation"]}}
    assert clean_document(raw)["task"] == "text-generation"
    assert clean_document({**raw, "tags": {"pipeline_tag": []}})["task"] == "summarization"


def test_un_depot_sans_parametre_n_est_pas_un_modele():
    assert not is_model({"model_size": "0 params"})
    assert is_model({"model_size": "22.7M params"})
    assert is_model({"model_size": None})  # taille inconnue : on garde le modèle


# --- Bout en bout sur MongoDB : raw -> clean, schéma respecté, relance sans doublon ---


def test_nettoyage_complet_respecte_le_schema(db, monkeypatch):
    raw = raw_de_la_fiche_enregistree()
    db[RAW].insert_one(raw)
    db[RAW].insert_one({"model_id": "org/vide", "url": "https://huggingface.co/org/vide", "task": "t", "scraped_at": "s"})
    # clean.main() se connecte avec get_database() : on lui donne la base de test
    monkeypatch.setattr(clean, "get_database", lambda: (db.client, db))
    monkeypatch.setattr(db.client, "close", lambda: None)  # la fixture ferme la connexion elle-même

    assert clean.main() == 0  # aucun document refusé par le schéma de clean
    assert db[CLEAN].count_documents({}) == 2
    assert db[CLEAN].find_one({"model_id": "facebook/bart-large-cnn"})["likes"] == 1650

    assert clean.main() == 0  # relance : remplacement, pas de doublon
    assert db[CLEAN].count_documents({}) == 2


def test_nettoyage_ecarte_les_depots_qui_ne_sont_pas_des_modeles(db, monkeypatch):
    raw = raw_de_la_fiche_enregistree()
    db[RAW].insert_many([raw, {**raw, "_id": 2, "model_id": "unslothai/repeat"}])
    monkeypatch.setattr(clean, "get_database", lambda: (db.client, db))
    monkeypatch.setattr(db.client, "close", lambda: None)
    assert clean.main() == 0
    assert db[CLEAN].count_documents({}) == 2

    # Le dépôt déjà présent dans clean en est retiré quand on découvre qu'il n'a aucun paramètre
    db[RAW].update_one({"model_id": "unslothai/repeat"}, {"$set": {"model_size": "0 params"}})
    assert clean.main() == 0
    assert db[CLEAN].distinct("model_id") == ["facebook/bart-large-cnn"]


def test_nettoyage_signale_un_document_refuse(db, monkeypatch):
    # Une règle de nettoyage boguée qui oublie des champs obligatoires : le schéma de clean refuse le document,
    # main() le signale (code de sortie 1) et n'écrit rien
    db[RAW].insert_one({"model_id": "org/x", "url": "u", "task": "t", "scraped_at": "s"})
    monkeypatch.setattr(clean, "clean_document", lambda raw: {"model_id": raw["model_id"], "missing_fields": []})
    monkeypatch.setattr(clean, "get_database", lambda: (db.client, db))
    monkeypatch.setattr(db.client, "close", lambda: None)
    assert clean.main() == 1
    assert db[CLEAN].count_documents({}) == 0
