"""Spider : parcourt les listes de modèles Hugging Face par tâche, puis chaque fiche de modèle."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import scrapy
from scrapy.spidermiddlewares.httperror import HttpError

from fitmodel_scraper.seen import SeenModels

# Adresse d'une page de liste : une tâche, triée par téléchargements, page n
LIST_URL = "https://huggingface.co/models?pipeline_tag={task}&sort=downloads&p={page}"
# Paramètres d'URL des étiquettes encore affichées sous forme de liens /models?clé=valeur
# (la licence et les datasets ne sont plus des liens de ce type : ils sont lus à part dans parse_model)
TAG_KEYS = ("language", "library", "pipeline_tag")


def strip_or_none(text):
    """Texte trouvé par un sélecteur, sans espaces autour ; None si le sélecteur n'a rien trouvé."""
    return text.strip() if text else None


class ModelsSpider(scrapy.Spider):
    # Nom utilisé pour lancer le spider : `scrapy crawl models`
    name = "models"
    # Le spider ne suit jamais de lien hors de huggingface.co
    allowed_domains = ["huggingface.co"]

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        # Scrapy crée le spider par cette méthode : on y ajoute la mémoire Redis des modèles déjà collectés
        spider = super().from_crawler(crawler, *args, **kwargs)
        spider.seen = SeenModels(crawler.settings.get("REDIS_URL"))
        return spider

    def start_requests(self):
        # Une première requête (page 0) par tâche configurée dans settings.py
        for task in self.settings.getlist("SCRAPER_TASKS"):
            yield scrapy.Request(
                LIST_URL.format(task=task, page=0),
                callback=self.parse_list,
                errback=self.on_error,
                cb_kwargs={"task": task, "page": 0},
            )

    def parse_list(self, response, task, page):
        # Chaque carte de modèle de la page de liste
        cards = response.css("article.overview-card-wrapper")
        # Page vide : fin de la liste pour cette tâche (ou structure du site changée)
        if not cards:
            self.logger.warning("Aucune carte trouvée : tâche=%s page=%s", task, page)
            self.crawler.stats.inc_value("fitmodel/empty_list_page")
            if page == 0:
                # Une PREMIÈRE page sans carte n'est jamais normale : alerte en fin de collecte (closed)
                self.crawler.stats.inc_value("fitmodel/empty_first_list_page")
            return
        # Ce que chaque carte nous apprend, avant même d'ouvrir la fiche
        listed = []
        for card in cards:
            # Lien relatif vers la fiche, ex : /facebook/bart-large-cnn
            href = card.css("a::attr(href)").get()
            if not href:
                # Carte sans lien : on la compte au lieu de planter
                self.crawler.stats.inc_value("fitmodel/card_without_link")
                continue
            listed.append(
                {
                    "href": href,
                    # Identifiant du modèle : /facebook/bart-large-cnn -> facebook/bart-large-cnn
                    "model_id": href.strip("/"),
                    # Date de dernière mise à jour : déjà au format ISO dans l'attribut datetime,
                    # ex : <time datetime="2024-02-13T18:02:05">Feb 13, 2024</time>
                    "last_modified": card.css("time::attr(datetime)").get(),
                    # Textes visibles de la carte, sans les séparateurs "•" (nettoyés au lot 3)
                    "card_texts": [t.strip() for t in card.css("::text").getall() if t.strip() and t.strip() != "•"],
                }
            )
        # Collecte incrémentale : une fiche dont la date de mise à jour est déjà connue de Redis n'a pas changé
        # depuis la dernière collecte, on ne la retélécharge pas. SCRAPER_INCREMENTAL=false force à tout relire.
        unchanged = set()
        if self.settings.getbool("SCRAPER_INCREMENTAL", True):
            unchanged = self.seen.unchanged({card["model_id"]: card["last_modified"] for card in listed})
        for card in listed:
            if card["model_id"] in unchanged:
                self.crawler.stats.inc_value("fitmodel/skipped_unchanged")
                continue
            # On visite la fiche du modèle, en transmettant ce qu'on sait déjà
            yield response.follow(
                card["href"],
                callback=self.parse_model,
                errback=self.on_error,
                cb_kwargs={"task": task, "list_card_texts": card["card_texts"], "last_modified": card["last_modified"]},
            )
        # Page suivante, tant qu'on n'a pas atteint le maximum configuré
        if page + 1 < self.settings.getint("SCRAPER_MAX_PAGES_PER_TASK"):
            yield scrapy.Request(
                LIST_URL.format(task=task, page=page + 1),
                callback=self.parse_list,
                errback=self.on_error,
                cb_kwargs={"task": task, "page": page + 1},
            )

    def parse_model(self, response, task, list_card_texts, last_modified=None):
        # Nombre de fiches lues : sert à calculer la part de fiches sans tel ou tel champ (closed)
        self.crawler.stats.inc_value("fitmodel/model_pages")
        # Identifiant du modèle à partir de l'URL : /facebook/bart-large-cnn -> facebook/bart-large-cnn
        model_id = urlparse(response.url).path.strip("/")
        # Étiquettes de la fiche, lues dans l'URL des liens (?language=en, ?library=transformers…)
        tags = {key: [] for key in TAG_KEYS}
        for href in response.css('a[href*="/models?"]::attr(href)').getall():
            for key, values in parse_qs(urlparse(href).query).items():
                if key in tags:
                    # "language:en" -> "en" (certaines valeurs sont préfixées par leur type)
                    tags[key].extend(v.split(":", 1)[-1] for v in values)
        # La licence n'est plus un lien (changement du site constaté le 15/12/2026) :
        # on lit le texte affiché juste après le libellé « License: », ex : <span>License:</span> <span>mit</span>
        tags["license"] = response.xpath('//span[normalize-space()="License:"]/following-sibling::span[1]/text()').getall()
        # Les datasets (d'entraînement ou d'évaluation) sont des liens /datasets/organisation/nom?… :
        # on enlève le paramètre éventuel (?eval_result=…) et on garde "organisation/nom"
        dataset_links = response.css('a[href^="/datasets/"]::attr(href)').getall()
        tags["dataset"] = ["/".join(urlparse(href).path.split("/")[2:4]) for href in dataset_links]
        # Dédoublonne chaque liste d'étiquettes en gardant l'ordre
        tags = {key: list(dict.fromkeys(vals)) for key, vals in tags.items()}
        # Statistiques de la fiche, repérées grâce à leur libellé affiché (plus stable que les classes CSS).
        # On garde le texte tel qu'affiché ("1,020,740", "1.65k", "0.4B params") : conversion en nombres au lot 3.
        # Téléchargements du dernier mois : <dt>Downloads last month</dt> <dd>1,020,740</dd>
        downloads = strip_or_none(
            response.xpath('//dt[contains(., "Downloads last month")]/following-sibling::dd[1]/text()').get()
        )
        # Likes : texte du bouton qui ouvre la liste des personnes ayant aimé le modèle
        likes = strip_or_none(response.css('button[title="See users who liked this repository"]::text').get())
        # Taille du modèle : <div>Model size</div> <div>0.4B params</div> (absente pour certains formats)
        model_size = strip_or_none(
            response.xpath('//div[normalize-space()="Model size"]/following-sibling::div[1]/text()').get()
        )
        # Bloc de texte de la model card (classe stable "model-card-content", pas la classe générée)
        card = response.css(".model-card-content")
        card_text = " ".join(t.strip() for t in card.css("::text").getall() if t.strip())
        # Fiche sans texte : on le signale dans les logs au lieu de l'ignorer en silence
        if not card_text:
            self.logger.warning("Model card vide : %s", model_id)
        # Un compteur par champ absent, affiché dans les statistiques de fin de collecte
        # (ex : fitmodel/missing_field/likes = 12). Certains manques sont normaux (modèle sans licence),
        # mais un compteur qui grimpe d'un coup signale que le site a sans doute changé.
        expected_fields = {
            "last_modified": last_modified,
            "downloads": downloads,
            "likes": likes,
            "model_size": model_size,
            "license": tags["license"],
            "card_text": card_text,
        }
        for field, value in expected_fields.items():
            if not value:
                self.crawler.stats.inc_value(f"fitmodel/missing_field/{field}")
        # L'item brut, stocké tel quel dans Mongo `raw` (le nettoyage vient au lot 3)
        yield {
            "model_id": model_id,
            "url": response.url,
            "task": task,
            "last_modified": last_modified,
            "downloads": downloads,
            "likes": likes,
            "model_size": model_size,
            "list_card_texts": list_card_texts,
            "tags": tags,
            "card_text": card_text,
            "card_html": card.get(),
            "http_status": response.status,
            "scraped_at": datetime.now(UTC).isoformat(),
        }

    def closed(self, reason):
        # Appelée par Scrapy à la fin de la collecte : les fiches lues ressemblent-elles à d'habitude ?
        # Sinon, le site a probablement changé de structure : on le dit clairement (ERROR + compteur).
        stats = self.crawler.stats
        alerts = []
        if stats.get_value("fitmodel/empty_first_list_page"):
            alerts.append("une première page de liste ne contient aucune carte de modèle")
        if stats.get_value("fitmodel/dropped/empty_page"):
            alerts.append(f"{stats.get_value('fitmodel/dropped/empty_page')} fiche(s) vide(s) écartée(s)")
        # Part de fiches sans un champ donné, seulement sur assez de fiches pour que ce soit significatif
        # (une collecte incrémentale peut ne relire que 2 ou 3 fiches)
        # (valeurs par défaut identiques à settings.py, pour un spider créé sans les réglages du projet)
        pages = stats.get_value("fitmodel/model_pages", 0)
        if pages >= self.settings.getint("SCRAPER_ALERT_MIN_PAGES", 20):
            limit = self.settings.getfloat("SCRAPER_ALERT_MISSING_SHARE", 0.5)
            for key, missing in sorted(stats.get_stats().items()):
                if key.startswith("fitmodel/missing_field/") and missing / pages > limit:
                    field = key.removeprefix("fitmodel/missing_field/")
                    alerts.append(f"{missing}/{pages} fiches sans {field}")
        for alert in alerts:
            self.logger.error("Le site a probablement changé de structure : %s", alert)
            stats.inc_value("fitmodel/alert")

    def on_error(self, failure):
        # Appelée par Scrapy quand une requête échoue : page introuvable (404), 429 toujours là après les
        # réessais (RETRY_TIMES dans settings.py), délai dépassé… On compte et on journalise l'erreur,
        # la collecte continue avec les autres pages.
        if failure.check(HttpError):
            # Le serveur a répondu, mais avec un code d'erreur
            status = failure.value.response.status
            self.logger.error("Erreur HTTP %s : %s", status, failure.request.url)
            self.crawler.stats.inc_value(f"fitmodel/http_error/{status}")
        else:
            # Pas de réponse du tout (coupure réseau, délai dépassé, nom de domaine introuvable…)
            self.logger.error("Requête échouée (%s) : %s", failure.type.__name__, failure.request.url)
            self.crawler.stats.inc_value("fitmodel/request_failed")
