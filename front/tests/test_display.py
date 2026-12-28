"""Tests de la mise en forme (display.py)."""

from fitmodel_front import display

MODEL = {
    "model_id": "facebook/bart-large-cnn",
    "author": "facebook",
    "name": "bart-large-cnn",
    "task": "summarization",
    "license": "mit",
    "downloads": 1020740,
    "params_billions": 0.4,
    "last_modified": "2024-02-13T18:02:05Z",
    "url": "https://huggingface.co/facebook/bart-large-cnn",
    "highlight": {"name": "<mark>bart</mark>-large-cnn", "description": ["<mark>Summarizing</mark> news"]},
}


def test_numbers_sizes_and_dates_are_written_in_french():
    assert display.number(1020740) == "1\u00a0020\u00a0740"
    assert display.model_size(0.4) == "400\u00a0M de paramètres"
    assert display.model_size(7.2) == "7,2\u00a0Md de paramètres"
    assert display.model_size(8.0) == "8\u00a0Md de paramètres"
    assert display.date("2024-02-13T18:02:05Z") == "13/02/2024"


def test_result_shows_the_highlighted_words_and_the_facts():
    html = display.result_html(MODEL)
    assert "<mark>bart</mark>-large-cnn" in html
    assert "<mark>Summarizing</mark> news" in html
    assert "Résumé · mit · 400\u00a0M de paramètres" in html
    assert 'href="https://huggingface.co/facebook/bart-large-cnn"' in html


def test_html_found_in_a_model_card_is_neutralised():
    # Une fiche vient d'Internet : son texte ne doit jamais devenir du code dans notre page
    text = '<script>alert(1)</script> <img src=x onerror=alert(1)> <mark>news</mark>'
    html = display.highlighted(text)
    assert "<script" not in html
    assert "<img" not in html
    assert "<mark>news</mark>" in html


def test_only_hugging_face_links_are_clickable():
    for url in ("javascript:alert(1)", "https://huggingface.co.exemple.com/x", None):
        assert "<a " not in display.result_html({**MODEL, "url": url})


def test_unknown_values_are_simply_not_shown():
    html = display.result_html({"model_id": "org/x", "name": "x", "author": "org", "task": None, "downloads": None})
    assert "None" not in html
    assert "<strong>x</strong>" in html
