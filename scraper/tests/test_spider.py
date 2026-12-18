"""Tests du spider sur des pages Hugging Face enregistrées (dossier tests/pages) : aucun accès à Internet.

Lancer les tests depuis le dossier scraper/ : `uv run pytest`
"""

from pathlib import Path

import fakeredis
import pytest
import scrapy
from scrapy.exceptions import DropItem
from scrapy.http import HtmlResponse
from scrapy.spidermiddlewares.httperror import HttpError
from scrapy.utils.test import get_crawler
from twisted.python.failure import Failure

from fitmodel_scraper.pipelines import RedisSeenPipeline, ValidationPipeline
from fitmodel_scraper.seen import SeenModels
from fitmodel_scraper.spiders.models import ModelsSpider

# Dossier qui contient les extraits de vraies pages Hugging Face
PAGES = Path(__file__).parent / "pages"
LIST_URL = "https://huggingface.co/models?pipeline_tag=summarization&sort=downloads&p=0"
MODEL_URL = "https://huggingface.co/facebook/bart-large-cnn"


def make_spider(max_pages=2, **settings):
    """Crée le spider comme le ferait `scrapy crawl`, avec ses réglages et ses statistiques.

    Sa mémoire Redis est remplacée par un faux Redis vide, en mémoire (fakeredis) : les tests ne dépendent
    ni du Redis de la machine, ni de ce qu'une vraie collecte y a laissé.
    """
    # Port 1 : aucun Redis n'y répond, le vrai Redis n'est donc jamais touché par les tests
    crawler = get_crawler(
        ModelsSpider, {"SCRAPER_MAX_PAGES_PER_TASK": max_pages, "REDIS_URL": "redis://localhost:1/0", **settings}
    )
    spider = ModelsSpider.from_crawler(crawler)
    spider.seen = SeenModels(client=fakeredis.FakeRedis(decode_responses=True))
    return spider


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


# --- Collecte incrémentale (lot 4) ---

# Dates de mise à jour lues sur les cartes de la page de liste enregistrée
BART = "facebook/bart-large-cnn"
BART_DATE = "2024-02-13T18:02:05"


def parse_saved_list(spider):
    return list(spider.parse_list(make_response(LIST_URL, read_page("liste_summarization.html")), "summarization", 0))


def test_liste_saute_les_fiches_inchangees():
    spider = make_spider(max_pages=1)
    # bart-large-cnn a déjà été collecté, avec la même date que sur sa carte : inchangé
    spider.seen.remember(BART, BART_DATE)
    # long-t5 a déjà été collecté, mais sa date a changé depuis : à retélécharger
    spider.seen.remember("pszemraj/long-t5-tglobal-base-sci-simplify", "2024-01-01T00:00:00")
    requests = parse_saved_list(spider)
    assert [r.url for r in requests] == [
        "https://huggingface.co/pszemraj/long-t5-tglobal-base-sci-simplify",
        "https://huggingface.co/sshleifer/distilbart-cnn-12-6",
    ]
    assert spider.crawler.stats.get_value("fitmodel/skipped_unchanged") == 1


def test_liste_relit_tout_si_l_incremental_est_desactive():
    spider = make_spider(max_pages=1, SCRAPER_INCREMENTAL="false")
    spider.seen.remember(BART, BART_DATE)
    assert len(parse_saved_list(spider)) == 3


def test_liste_sans_redis_telecharge_tout():
    spider = make_spider(max_pages=1)
    # Redis en panne : ce faux serveur refuse toute connexion
    server = fakeredis.FakeServer()
    server.connected = False
    spider.seen = SeenModels(client=fakeredis.FakeRedis(server=server, decode_responses=True))
    assert not spider.seen.available
    # La collecte continue, simplement sans mémoire : les 3 fiches sont téléchargées
    assert len(parse_saved_list(spider)) == 3


def test_redis_retient_la_date_apres_l_ecriture_dans_mongo():
    spider = make_spider()
    RedisSeenPipeline().process_item({"model_id": BART, "last_modified": BART_DATE}, spider)
    assert spider.seen.unchanged({BART: BART_DATE}) == {BART}


# --- Aucun document vide (lot 4) ---


def test_validation_ecarte_une_fiche_vide():
    spider = make_spider()
    empty = make_response(MODEL_URL, "<html><body><p>Page inattendue</p></body></html>")
    item = next(spider.parse_model(empty, task="summarization", list_card_texts=[], last_modified=BART_DATE))
    with pytest.raises(DropItem):
        ValidationPipeline().process_item(item, spider)
    assert spider.crawler.stats.get_value("fitmodel/dropped/empty_page") == 1


def test_validation_garde_une_vraie_fiche():
    spider = make_spider()
    page = make_response(MODEL_URL, read_page("fiche_bart-large-cnn.html"))
    item = next(spider.parse_model(page, task="summarization", list_card_texts=[], last_modified=BART_DATE))
    assert ValidationPipeline().process_item(item, spider) is item


# --- Alerte quand le site change (lot 4) ---


def parse_model_pages(spider, html, count):
    """Lit `count` fiches identiques, comme une collecte de `count` modèles."""
    for i in range(count):
        page = make_response(f"https://huggingface.co/org/model-{i}", html)
        next(spider.parse_model(page, task="summarization", list_card_texts=[], last_modified=BART_DATE))


def test_alerte_si_la_classe_css_des_cartes_est_renommee(caplog):
    spider = make_spider()
    # Le site renomme demain la classe CSS des cartes de la liste
    html = read_page("liste_summarization.html").replace("overview-card-wrapper", "model-card-v2")
    assert list(spider.parse_list(make_response(LIST_URL, html), "summarization", 0)) == []
    spider.closed("finished")
    assert spider.crawler.stats.get_value("fitmodel/alert") == 1
    assert "aucune carte de modèle" in caplog.text


def test_alerte_si_un_champ_disparait_de_la_plupart_des_fiches(caplog):
    spider = make_spider()
    # Le site renomme le libellé des téléchargements : le sélecteur ne trouve plus rien
    html = read_page("fiche_bart-large-cnn.html").replace("Downloads last month", "Monthly downloads")
    parse_model_pages(spider, html, 25)
    spider.closed("finished")
    assert spider.crawler.stats.get_value("fitmodel/alert") == 1
    assert "25/25 fiches sans downloads" in caplog.text


def test_pas_d_alerte_sur_un_site_normal():
    spider = make_spider()
    parse_model_pages(spider, read_page("fiche_bart-large-cnn.html"), 25)
    spider.closed("finished")
    assert spider.crawler.stats.get_value("fitmodel/alert") is None


def test_pas_d_alerte_sur_trop_peu_de_fiches():
    # Une collecte incrémentale peut ne relire que 3 fiches : une proportion sur 3 fiches ne veut rien dire
    spider = make_spider()
    html = read_page("fiche_bart-large-cnn.html").replace("Downloads last month", "Monthly downloads")
    parse_model_pages(spider, html, 3)
    spider.closed("finished")
    assert spider.crawler.stats.get_value("fitmodel/alert") is None
