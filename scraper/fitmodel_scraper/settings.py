"""Réglages Scrapy du projet Fitmodel (lus automatiquement par `scrapy crawl`)."""

import os

# Nom du projet et emplacement des spiders
BOT_NAME = "fitmodel_scraper"
SPIDER_MODULES = ["fitmodel_scraper.spiders"]

# --- Politesse envers Hugging Face ---
# On respecte le robots.txt du site
ROBOTSTXT_OBEY = True
# On s'identifie honnêtement, avec un moyen de nous contacter (bonne pratique de scraping)
USER_AGENT = "fitmodel-bot/0.1 (projet etudiant ESIEE; +https://github.com/maximilien-muller1/fitmodel)"
# Pause minimale entre deux requêtes vers le même site, en secondes (réglable via .env)
DOWNLOAD_DELAY = float(os.getenv("DOWNLOAD_DELAY", "2"))
# Au plus 2 requêtes en parallèle vers Hugging Face
CONCURRENT_REQUESTS_PER_DOMAIN = 2
# AutoThrottle ralentit automatiquement si le serveur répond lentement
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = DOWNLOAD_DELAY
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0

# --- Robustesse ---
# Codes HTTP pour lesquels Scrapy réessaie la requête (429 = trop de requêtes, 5xx = erreur serveur)
RETRY_ENABLED = True
RETRY_TIMES = 3
RETRY_HTTP_CODES = [429, 500, 502, 503, 504]
# Abandonne une requête au bout de 30 s sans réponse
DOWNLOAD_TIMEOUT = 30

# --- Périmètre de la collecte (réglable via .env) ---
# Tâches Hugging Face à collecter, séparées par des virgules
SCRAPER_TASKS = os.getenv(
    "SCRAPER_TASKS",
    "text-generation,summarization,feature-extraction,text-classification,question-answering",
).split(",")
# Nombre maximum de pages de liste par tâche (30 modèles par page) : 2 pages x 5 tâches ≈ 300 modèles
SCRAPER_MAX_PAGES_PER_TASK = int(os.getenv("SCRAPER_MAX_PAGES_PER_TASK", "2"))

# --- Stockage ---
# Ce que devient chaque item, dans l'ordre des nombres : validation (aucun document vide),
# écriture dans MongoDB, puis date retenue dans Redis
ITEM_PIPELINES = {
    "fitmodel_scraper.pipelines.ValidationPipeline": 200,
    "fitmodel_scraper.pipelines.MongoRawPipeline": 300,
    "fitmodel_scraper.pipelines.RedisSeenPipeline": 400,
}
# Adresse de MongoDB : localhost depuis le Mac, "mongo" depuis Docker Compose
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "fitmodel")
# Adresse de Redis, qui garde la date de mise à jour des modèles déjà collectés (collecte incrémentale, lot 4)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
# Alerte « le site a probablement changé » en fin de collecte : quand plus de la moitié des fiches n'ont pas
# un champ (manques normaux mesurés sur 300 fiches : taille 30 %, licence 21 %, texte 4 %, autres 0 %),
# à condition d'avoir lu au moins 20 fiches (en dessous, la proportion ne veut rien dire)
SCRAPER_ALERT_MISSING_SHARE = 0.5
SCRAPER_ALERT_MIN_PAGES = 20
# Collecte incrémentale : "true" saute les fiches inchangées ; "false" retélécharge tout
# (utile après l'ajout d'un champ au spider, qu'il faut alors relire sur toutes les fiches)
SCRAPER_INCREMENTAL = os.getenv("SCRAPER_INCREMENTAL", "true")

# --- Divers ---
# Supprime l'avertissement de dépréciation affiché au démarrage
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
# Encodage des exports éventuels (-o fichier.json)
FEED_EXPORT_ENCODING = "utf-8"
LOG_LEVEL = "INFO"
