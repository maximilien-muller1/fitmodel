"""Tests de la requête Elasticsearch construite pour /search, et de la mise en forme de la réponse (sans Elasticsearch)."""

from datetime import date

from fitmodel_api.search import FACETS, SearchParams, build_search_body, format_response


def test_sans_texte_tous_les_modeles():
    body = build_search_body(SearchParams())
    assert body["query"]["function_score"]["query"]["bool"]["must"] == {"match_all": {}}
    assert "highlight" not in body  # rien à surligner
    assert "sort" not in body  # tri par pertinence = tri par défaut d'Elasticsearch


def test_texte_cherche_dans_le_nom_et_la_description():
    body = build_search_body(SearchParams(q="  summarization of news "))
    multi_match = body["query"]["function_score"]["query"]["bool"]["must"]["multi_match"]
    assert multi_match["query"] == "summarization of news"
    assert multi_match["fields"] == ["name^3", "description"]
    assert set(body["highlight"]["fields"]) == {"name", "description"}


def test_valeurs_d_une_meme_facette_en_ou_facettes_differentes_en_et():
    params = SearchParams(filters={"license": ["mit", "apache-2.0"], "task": ["summarization"]})
    post_filter = build_search_body(params)["post_filter"]["bool"]["filter"]
    # un filtre terms par facette (OU entre ses valeurs), tous obligatoires (ET entre facettes)
    assert {"terms": {"license": ["mit", "apache-2.0"]}} in post_filter
    assert {"terms": {"task": ["summarization"]}} in post_filter
    assert len(post_filter) == 2


def test_parametre_d_url_vers_champ_de_l_index():
    params = SearchParams(filters={"language": ["en"], "library": ["transformers"]})
    post_filter = build_search_body(params)["post_filter"]["bool"]["filter"]
    assert {"terms": {"languages": ["en"]}} in post_filter
    assert {"terms": {"libraries": ["transformers"]}} in post_filter


def test_facette_vide_ou_inconnue_ignoree():
    params = SearchParams(filters={"license": [], "inconnue": ["x"]})
    assert build_search_body(params)["post_filter"]["bool"]["filter"] == []


def test_compteurs_a_facettes_disjonctives():
    params = SearchParams(filters={"license": ["mit"], "task": ["summarization"]})
    aggs = build_search_body(params)["aggs"]
    assert set(aggs) == set(FACETS)
    # Le compteur des licences ignore le filtre de licence, mais applique celui de la tâche…
    assert aggs["license"]["filter"]["bool"]["filter"] == [{"terms": {"task": ["summarization"]}}]
    # … et inversement
    assert aggs["task"]["filter"]["bool"]["filter"] == [{"terms": {"license": ["mit"]}}]
    # Les autres compteurs appliquent les deux filtres
    assert len(aggs["language"]["filter"]["bool"]["filter"]) == 2
    assert aggs["language"]["aggs"]["values"]["terms"]["field"] == "languages"


def test_filtres_de_plage_dans_la_requete():
    params = SearchParams(max_params=8, updated_after=date(2025, 1, 1))
    filters = build_search_body(params)["query"]["function_score"]["query"]["bool"]["filter"]
    assert {"range": {"params_billions": {"lte": 8}}} in filters
    assert {"range": {"last_modified": {"gte": "2025-01-01"}}} in filters


def test_tri_et_pagination():
    body = build_search_body(SearchParams(sort="downloads", page=3, size=20))
    assert body["sort"] == [{"downloads": {"order": "desc", "missing": "_last"}}]
    assert body["from_"] == 40
    assert body["size"] == 20
    assert body["track_total_hits"] is True


# --- Mise en forme de la réponse ---

ES_RESPONSE = {
    "hits": {
        "total": {"value": 2},
        "hits": [
            {
                "_score": 3.2,
                "_source": {
                    "model_id": "facebook/bart-large-cnn",
                    "name": "bart-large-cnn",
                    "license": "mit",
                    "downloads": 1020740,
                    "description": "BART model fine-tuned for summarization.",
                },
                "highlight": {"description": ["fine-tuned for <mark>summarization</mark>."]},
            },
            {
                "_score": 1.1,
                "_source": {"model_id": "org/sans-description", "name": "sans-description"},
            },
        ],
    },
    "aggregations": {
        "license": {"doc_count": 2, "values": {"buckets": [{"key": "mit", "doc_count": 1}]}},
        "task": {"doc_count": 2, "values": {"buckets": []}},
    },
}


def test_format_response():
    response = format_response(ES_RESPONSE, SearchParams(q="summarization", page=1, size=10))
    assert response["total"] == 2
    first, second = response["results"]
    assert first["model_id"] == "facebook/bart-large-cnn"
    assert first["score"] == 3.2
    assert first["highlight"] == {"name": None, "description": ["fine-tuned for <mark>summarization</mark>."]}
    assert first["likes"] is None  # champ absent de l'index -> null
    assert second["highlight"]["description"] == []
    assert response["facets"]["license"] == [{"value": "mit", "count": 1}]
    assert response["facets"]["language"] == []  # agrégation absente -> liste vide


def test_sans_surlignage_debut_de_la_description():
    hit = ES_RESPONSE["hits"]["hits"][0] | {"highlight": {}}
    response = format_response({"hits": {"total": {"value": 1}, "hits": [hit]}}, SearchParams())
    assert response["results"][0]["highlight"]["description"] == ["BART model fine-tuned for summarization."]
