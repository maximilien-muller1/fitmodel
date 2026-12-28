"""Tests du stockage MongoDB (schémas et index), sur une vraie base MongoDB.

Base de test séparée (`fitmodel_test`), supprimée à chaque test. Sans MongoDB joignable, ces tests sont
ignorés (skip) : `docker compose up -d mongo` avant `uv run pytest` pour les lancer en local. Dans la CI,
le job `tests` démarre un MongoDB.
"""

from pathlib import Path

import pytest
from bson import json_util
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, ServerSelectionTimeoutError, WriteError

from fitmodel_scraper.storage import CLEAN, MONGO_URI, RAW, prepare_database

# Les 5 documents d'exemple au format `clean`, utilisés aussi par la CI pour tester la réindexation
EXEMPLES = Path(__file__).parents[2] / "scripts" / "exemples_clean.json"


@pytest.fixture
def db():
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    try:
        client.admin.command("ping")
    except ServerSelectionTimeoutError:
        pytest.skip("MongoDB n'est pas joignable (lancer `docker compose up -d mongo`)")
    client.drop_database("fitmodel_test")
    database = client["fitmodel_test"]
    prepare_database(database)
    yield database
    client.drop_database("fitmodel_test")
    client.close()


def exemple():
    """Un document `clean` valide (le premier des exemples), modifiable par chaque test."""
    return json_util.loads(EXEMPLES.read_text(encoding="utf-8"))[0]


# --- clean : schéma strict ---


def test_clean_accepte_les_exemples(db):
    # json_util lit le format étendu de MongoDB : {"$date": "..."} devient une vraie date
    docs = json_util.loads(EXEMPLES.read_text(encoding="utf-8"))
    db[CLEAN].insert_many(docs)
    assert db[CLEAN].count_documents({}) == 5


def test_clean_refuse_un_champ_inconnu(db):
    doc = exemple() | {"champ_imprevu": 1}
    with pytest.raises(WriteError):
        db[CLEAN].insert_one(doc)


def test_clean_refuse_un_nombre_reste_en_texte(db):
    # Ce que contiendrait clean si le nettoyage oubliait de convertir « 1.65k »
    doc = exemple() | {"likes": "1.65k"}
    with pytest.raises(WriteError):
        db[CLEAN].insert_one(doc)


def test_clean_refuse_une_date_en_texte(db):
    doc = exemple() | {"last_modified": "2024-02-13T18:02:05Z"}
    with pytest.raises(WriteError):
        db[CLEAN].insert_one(doc)


def test_clean_refuse_un_champ_obligatoire_absent(db):
    doc = exemple()
    del doc["license"]
    with pytest.raises(WriteError):
        db[CLEAN].insert_one(doc)


def test_clean_accepte_les_champs_facultatifs_absents(db):
    # Fiche sans téléchargements, likes, taille ni date affichés : le document est accepté
    doc = exemple()
    for field in ("downloads", "likes", "params_billions", "last_modified", "description"):
        del doc[field]
    doc["missing_fields"] = ["downloads", "likes", "params_billions", "last_modified", "description"]
    db[CLEAN].insert_one(doc)
    assert db[CLEAN].count_documents({}) == 1


# --- raw : schéma souple ---


def test_raw_accepte_les_valeurs_brutes(db):
    doc = {
        "model_id": "facebook/bart-large-cnn",
        "url": "https://huggingface.co/facebook/bart-large-cnn",
        "task": "summarization",
        "scraped_at": "2026-12-15T10:00:00+00:00",
        "likes": "1.65k",  # texte brut, accepté dans raw (D8)
        "champ_ajoute_par_un_futur_lot": True,
    }
    db[RAW].insert_one(doc)
    assert db[RAW].count_documents({}) == 1


def test_raw_refuse_un_document_sans_model_id(db):
    with pytest.raises(WriteError):
        db[RAW].insert_one({"url": "https://huggingface.co/x", "task": "summarization", "scraped_at": "2026"})


# --- Index ---


@pytest.mark.parametrize("collection", [RAW, CLEAN])
def test_model_id_est_unique(db, collection):
    doc = exemple() if collection == CLEAN else {"model_id": "a/b", "url": "u", "task": "t", "scraped_at": "s"}
    db[collection].insert_one(doc)
    doc.pop("_id")
    with pytest.raises(DuplicateKeyError):
        db[collection].insert_one(doc)


def test_prepare_database_peut_etre_relancee(db):
    # Deuxième appel (comme à chaque démarrage du scraper) : aucune erreur, mêmes index
    prepare_database(db)
    assert sorted(db[CLEAN].index_information()) == ["_id_", "model_id_1"]


def test_prepare_database_sur_une_base_du_lot_1(db):
    # Base créée avant ce lot : raw existe sans schéma, avec l'index du lot 1 ; prepare_database l'adopte
    client = db.client
    client.drop_database("fitmodel_test")
    db["raw"].create_index("model_id", unique=True)
    db["raw"].insert_one({"model_id": "ancien/modele", "url": "u", "task": "t", "scraped_at": "s"})
    prepare_database(db)  # ne doit pas lever d'erreur (même index, schéma ajouté à la collection existante)
    assert db[RAW].count_documents({}) == 1
    assert "validator" in db.command("listCollections", filter={"name": RAW})["cursor"]["firstBatch"][0]["options"]
