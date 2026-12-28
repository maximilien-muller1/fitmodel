"""Tests de la page (app.py) avec AppTest, l'outil de test de Streamlit : la page est exécutée sans navigateur.

L'API est remplacée par une fausse API qui note les paramètres reçus.
"""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from fitmodel_front import client

APP = str(Path(__file__).parent.parent / "app.py")


class FakeApi:
    def __init__(self):
        self.calls = []  # paramètres de chaque recherche reçue
        self.total = 25
        self.problem = None

    def search(self, params):
        self.calls.append({**params})
        if self.problem:
            raise client.ApiProblem(self.problem)
        # Comme la vraie API : les compteurs dépendent de la recherche
        licenses = [{"value": "mit", "count": 5}] if params["q"] else [
            {"value": "apache-2.0", "count": 17},
            {"value": "mit", "count": 8},
        ]
        names = [f"model-{params['page']}-{i}" for i in range(min(self.total, 2))]
        return {
            "total": self.total,
            "results": [{"model_id": f"org/{n}", "author": "org", "name": n, "highlight": {}} for n in names],
            "facets": {"license": licenses, "task": [{"value": "summarization", "count": 3}]},
        }

    def similar(self, model_id):
        return [{"model_id": f"{model_id}-cousin", "task": "summarization"}]


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(client, "search", fake.search)
    monkeypatch.setattr(client, "similar", fake.similar)
    st.cache_data.clear()
    return fake


@pytest.fixture
def page(api):
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    return app


def by_label(elements, label):
    return next(element for element in elements if element.label == label)


def html(app):
    return " ".join(element.proto.body for element in app.get("html"))


def test_first_visit_shows_every_model(api, page):
    assert "**25 modèles**" in [m.value for m in page.markdown]
    assert "model-1-0" in html(page)
    assert api.calls[-1]["q"] is None


def test_filters_show_their_counters(page):
    assert by_label(page.multiselect, "Licence").options == ["apache-2.0 (17)", "mit (8)"]
    assert by_label(page.multiselect, "Tâche").options == ["Résumé (3)"]


def test_text_and_filters_are_sent_to_the_api(api, page):
    page.text_input(key="query").set_value("summarize ").run()
    by_label(page.selectbox, "Taille maximum").set_value("8 Md").run()
    by_label(page.selectbox, "Trier par").set_value("Téléchargements").run()
    by_label(page.multiselect, "Licence").set_value(["mit"]).run()
    assert not page.exception
    sent = api.calls[-1]
    assert (sent["q"], sent["max_params"], sent["sort"], sent["license"]) == ("summarize", 8, "downloads", ["mit"])


def test_a_chosen_filter_survives_when_its_counter_changes_or_disappears(api, page):
    by_label(page.multiselect, "Licence").set_value(["apache-2.0"]).run()
    # Avec un texte, la fausse API ne compte plus aucun modèle apache-2.0
    page.text_input(key="query").set_value("news").run()
    assert not page.exception
    licence = by_label(page.multiselect, "Licence")
    assert licence.value == ["apache-2.0"]
    assert "apache-2.0 (0)" in licence.options
    assert api.calls[-1]["license"] == ["apache-2.0"]


def test_clear_filters(api, page):
    by_label(page.multiselect, "Licence").set_value(["mit"]).run()
    by_label(page.selectbox, "Taille maximum").set_value("3 Md").run()
    by_label(page.button, "Effacer les filtres").click().run()
    assert not page.exception
    assert by_label(page.multiselect, "Licence").value == []
    assert by_label(page.selectbox, "Taille maximum").value == "Toutes"
    # Mêmes paramètres qu'à la première visite : réponse relue dans le cache, sans nouvel appel
    assert "**25 modèles**" in [m.value for m in page.markdown]


def test_pagination_and_return_to_page_one(api, page):
    assert by_label(page.button, "← Précédente").disabled
    by_label(page.button, "Suivante →").click().run()
    by_label(page.button, "Suivante →").click().run()
    assert api.calls[-1]["page"] == 3
    assert by_label(page.button, "Suivante →").disabled  # 25 résultats = 3 pages de 10
    # Une nouvelle recherche repart de la première page
    page.text_input(key="query").set_value("bart").run()
    assert api.calls[-1]["page"] == 1


def test_similar_models_open_without_a_new_search(api, page):
    searches = len(api.calls)
    page.button(key="similar-org/model-1-0").click().run()
    assert "org/model-1-0-cousin" in html(page)
    assert len(api.calls) == searches  # la limite de requêtes de l'API n'est pas entamée
    page.button(key="similar-org/model-1-0").click().run()
    assert "cousin" not in html(page)


def test_no_result(api):
    api.total = 0
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert "Aucun modèle" in app.info[0].value


def test_api_problem_is_shown_and_can_be_retried(api):
    api.problem = "Trop de recherches"
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    assert app.error[0].value == "Trop de recherches"
    api.problem = None
    by_label(app.button, "Réessayer").click().run()  # l'erreur n'est pas restée en cache
    assert not app.error
    assert "**25 modèles**" in [m.value for m in app.markdown]
