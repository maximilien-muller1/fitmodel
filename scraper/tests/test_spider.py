"""Tests du spider sur des pages Hugging Face enregistrées (dossier tests/pages) : aucun accès à Internet.

Lancer les tests depuis le dossier scraper/ : `uv run pytest`
"""

from pathlib import Path

import scrapy
from scrapy.http import HtmlResponse
from scrapy.spidermiddlewares.httperror import HttpError
from scrapy.utils.test import get_crawler
from twisted.python.failure import Failure

from fitmodel_scraper.spiders.models import ModelsSpider

# Dossier qui contient les extraits de vraies pages Hugging Face
PAGES = Path(__file__).parent / "pages"
LIST_URL = "https://huggingface.co/models?pipeline_tag=summarization&sort=downloads&p=0"
MODEL_URL = "https://huggingface.co/facebook/bart-large-cnn"


def make_spider(max_pages=2):
    """Crée le spider comme le ferait `scrapy crawl`, avec ses réglages et ses statistiques."""
    crawler = get_crawler(ModelsSpider, {"SCRAPER_MAX_PAGES_PER_TASK": max_pages})
    return ModelsSpider.from_crawler(crawler)


def make_response(url, html):
    """Fabrique une réponse HTTP comme celle que Scrapy passe aux fonctions parse_…"""
    return HtmlResponse(url=url, body=html.encode("utf-8"), encoding="utf-8")


def read_page(name):
    return (PAGES / name).read_text(encoding="utf-8")


# --- Page de liste ---


def test_liste_suit_chaque_fiche_et_la_page_suivante():
    spider = make_spider(max_pages=2)
    response = make_response(LIST_URL, read_page("liste_summarization.html"))
    requests = list(spider.parse_list(response, task="summarization", page=0))
    # 3 cartes dans la page enregistrée -> 3 fiches à visiter, puis la page suivante
    assert [r.url for r in requests] == [
        "https://huggingface.co/facebook/bart-large-cnn",
        "https://huggingface.co/pszemraj/long-t5-tglobal-base-sci-simplify",
        "https://huggingface.co/sshleifer/distilbart-cnn-12-6",
        "https://huggingface.co/models?pipeline_tag=summarization&sort=downloads&p=1",
    ]
    # La date de mise à jour lue sur la carte est transmise à la fiche
    assert requests[0].cb_kwargs["last_modified"] == "2024-02-13T18:02:05"
    assert requests[0].cb_kwargs["task"] == "summarization"


def test_liste_s_arrete_au_nombre_de_pages_maximum():
    spider = make_spider(max_pages=1)
    response = make_response(LIST_URL, read_page("liste_summarization.html"))
    requests = list(spider.parse_list(response, task="summarization", page=0))
    # Plus de page suivante : seulement les 3 fiches
    assert len(requests) == 3
    assert all("/models?" not in r.url for r in requests)


def test_liste_sans_carte_est_signalee():
    # Ce qu'on verrait si Hugging Face renommait la classe CSS des cartes
    spider = make_spider()
    response = make_response(LIST_URL, "<html><body><main>Rien ici</main></body></html>")
    requests = list(spider.parse_list(response, task="summarization", page=0))
    assert requests == []
    assert spider.crawler.stats.get_value("fitmodel/empty_list_page") == 1


# --- Fiche de modèle ---


def test_fiche_extrait_tous_les_champs():
    spider = make_spider()
    response = make_response(MODEL_URL, read_page("fiche_bart-large-cnn.html"))
    item = next(
        spider.parse_model(response, task="summarization", list_card_texts=[], last_modified="2024-02-13T18:02:05")
    )
    assert item["model_id"] == "facebook/bart-large-cnn"
    assert item["last_modified"] == "2024-02-13T18:02:05"
    assert item["downloads"] == "1,020,740"
    assert item["likes"] == "1.65k"
    assert item["model_size"] == "0.4B params"
    assert item["tags"]["license"] == ["mit"]
    assert item["tags"]["dataset"] == ["abisee/cnn_dailymail"]
    assert item["tags"]["language"] == ["en"]
    assert item["tags"]["pipeline_tag"] == ["summarization"]
    assert "BART" in item["card_text"]
    # Aucun champ manquant sur cette fiche complète
    assert spider.crawler.stats.get_value("fitmodel/missing_field/likes") is None


def test_fiche_vide_compte_les_champs_absents():
    # Une fiche dont la structure a changé : aucun sélecteur ne trouve rien
    spider = make_spider()
    response = make_response(MODEL_URL, "<html><body><p>Page inattendue</p></body></html>")
    item = next(spider.parse_model(response, task="summarization", list_card_texts=[]))
    # L'item est quand même produit, mais chaque champ absent est compté
    assert item["downloads"] is None
    assert item["card_text"] == ""
    stats = spider.crawler.stats
    for field in ("last_modified", "downloads", "likes", "model_size", "license", "card_text"):
        assert stats.get_value(f"fitmodel/missing_field/{field}") == 1


# --- Erreurs HTTP ---


def test_erreur_http_est_comptee():
    spider = make_spider()
    request = scrapy.Request("https://huggingface.co/modele/inexistant")
    response = HtmlResponse(url=request.url, status=404, body=b"", request=request)
    # Ce que Scrapy transmet à l'errback quand le serveur répond 404
    failure = Failure(HttpError(response, "Ignoring non-200 response"))
    failure.request = request
    spider.on_error(failure)
    assert spider.crawler.stats.get_value("fitmodel/http_error/404") == 1
