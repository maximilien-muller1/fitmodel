"""Spider : parcourt les listes de modèles Hugging Face par tâche, puis chaque fiche de modèle."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import scrapy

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

    def start_requests(self):
        # Une première requête (page 0) par tâche configurée dans settings.py
        for task in self.settings.getlist("SCRAPER_TASKS"):
            yield scrapy.Request(
                LIST_URL.format(task=task, page=0),
                callback=self.parse_list,
                cb_kwargs={"task": task, "page": 0},
            )

    def parse_list(self, response, task, page):
        # Chaque carte de modèle de la page de liste
        cards = response.css("article.overview-card-wrapper")
        # Page vide : fin de la liste pour cette tâche (ou structure du site changée)
        if not cards:
            self.logger.warning("Aucune carte trouvée : tâche=%s page=%s", task, page)
            self.crawler.stats.inc_value("fitmodel/empty_list_page")
            return
        for card in cards:
            # Lien relatif vers la fiche, ex : /facebook/bart-large-cnn
            href = card.css("a::attr(href)").get()
            # Date de dernière mise à jour du modèle : déjà au format ISO dans l'attribut datetime,
            # ex : <time datetime="2024-02-13T18:02:05">Feb 13, 2024</time> (servira à l'incrémental, lot 4)
            last_modified = card.css("time::attr(datetime)").get()
            # Textes visibles de la carte, sans les séparateurs "•" (nettoyés au lot 3)
            card_texts = [t.strip() for t in card.css("::text").getall() if t.strip() and t.strip() != "•"]
            # On visite la fiche du modèle, en transmettant ce qu'on sait déjà
            yield response.follow(
                href,
                callback=self.parse_model,
                cb_kwargs={"task": task, "list_card_texts": card_texts, "last_modified": last_modified},
            )
        # Page suivante, tant qu'on n'a pas atteint le maximum configuré
        if page + 1 < self.settings.getint("SCRAPER_MAX_PAGES_PER_TASK"):
            yield scrapy.Request(
                LIST_URL.format(task=task, page=page + 1),
                callback=self.parse_list,
                cb_kwargs={"task": task, "page": page + 1},
            )

    def parse_model(self, response, task, list_card_texts, last_modified=None):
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
        # Fiche sans texte : on le signale (compteur + log) au lieu de l'ignorer en silence
        if not card_text:
            self.logger.warning("Model card vide : %s", model_id)
            self.crawler.stats.inc_value("fitmodel/empty_model_card")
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
