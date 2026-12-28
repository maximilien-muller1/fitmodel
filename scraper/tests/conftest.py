"""Fixtures partagées par les tests (pytest charge ce fichier automatiquement)."""

import pytest
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError

from fitmodel_scraper.storage import MONGO_URI, prepare_database


@pytest.fixture
def db():
    """Une base MongoDB de test vide (`fitmodel_test`), préparée comme la vraie, supprimée après le test.

    Sans MongoDB joignable, le test est ignoré (skip) : `docker compose up -d mongo` avant `uv run pytest`
    pour le lancer en local. Dans la CI, le job `tests` démarre un MongoDB.
    """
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
