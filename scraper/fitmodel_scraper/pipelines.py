"""Pipelines : ce que Scrapy fait de chaque item extrait par le spider."""

from scrapy.exceptions import DropItem

from fitmodel_scraper.storage import RAW, get_database, prepare_database


class ValidationPipeline:
    """Écarte les fiches inutilisables avant l'écriture dans MongoDB : aucun document vide en base (lot 4).

    Une fiche est inutilisable quand rien de ce qu'on lit d'habitude sur la page n'a été trouvé : la page
    n'était pas une fiche de modèle, ou le site a changé de structure. Elle est comptée et journalisée, et
    comme elle n'atteint pas RedisSeenPipeline, elle sera retéléchargée à la prochaine collecte.
    """

    # Informations lues sur la fiche et presque toujours présentes : il en faut au moins une
    PAGE_FIELDS = ("card_text", "downloads", "likes")

    def process_item(self, item, spider):
        if not item.get("model_id"):
            spider.crawler.stats.inc_value("fitmodel/dropped/no_model_id")
            raise DropItem("fiche sans identifiant")
        if not any(item.get(field) for field in self.PAGE_FIELDS):
            spider.crawler.stats.inc_value("fitmodel/dropped/empty_page")
            # DropItem : Scrapy abandonne l'item (les pipelines suivants ne le voient pas) et le journalise
            raise DropItem(f"fiche vide, rien de lisible sur la page : {item['model_id']}")
        return item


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


class RedisSeenPipeline:
    """Retient dans Redis la date de mise à jour du modèle qui vient d'être enregistré (collecte incrémentale).

    Placé APRÈS MongoRawPipeline dans ITEM_PIPELINES : si l'écriture dans MongoDB échoue, l'item n'arrive
    jamais ici, donc le modèle n'est pas marqué « vu » et il sera retéléchargé à la prochaine collecte.
    """

    def process_item(self, item, spider):
        # spider.seen : la mémoire Redis créée par le spider (seen.py)
        spider.seen.remember(item["model_id"], item.get("last_modified"))
        return item
