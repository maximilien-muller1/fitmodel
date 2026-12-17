"""Pipelines : ce que Scrapy fait de chaque item extrait par le spider."""

from fitmodel_scraper.storage import RAW, get_database, prepare_database


class MongoRawPipeline:
    """Écrit chaque modèle dans la collection `raw` de MongoDB, sans doublon."""

    def __init__(self, mongo_uri, mongo_db):
        # On garde les paramètres de connexion lus dans settings.py
        self.mongo_uri = mongo_uri
        self.mongo_db = mongo_db

    @classmethod
    def from_crawler(cls, crawler):
        # Scrapy appelle cette méthode pour créer le pipeline avec les réglages du projet
        return cls(crawler.settings.get("MONGO_URI"), crawler.settings.get("MONGO_DB"))

    def open_spider(self, spider):
        # Au démarrage du spider : connexion à MongoDB, puis collections, schémas et index (storage.py)
        self.client, db = get_database(self.mongo_uri, self.mongo_db)
        prepare_database(db)
        self.collection = db[RAW]

    def close_spider(self, spider):
        # À la fin du spider : on ferme proprement la connexion
        self.client.close()

    def process_item(self, item, spider):
        # Upsert : met à jour le document s'il existe déjà, sinon le crée (pas de doublon à la relance)
        self.collection.update_one({"model_id": item["model_id"]}, {"$set": dict(item)}, upsert=True)
        # On renvoie l'item pour les éventuels pipelines suivants
        return item
