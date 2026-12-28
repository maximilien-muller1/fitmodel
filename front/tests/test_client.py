"""Tests des appels à l'API (client.py), sans réseau : requests.get est remplacé."""

import pytest
import requests

from fitmodel_front import client


def fake_response(status, body=b"{}", headers=None):
    response = requests.Response()
    response.status_code = status
    response._content = body
    response.headers.update(headers or {})
    return response


@pytest.fixture
def answer(monkeypatch):
    """Fixe la prochaine réponse de l'API et note les appels reçus."""
    calls = []

    def install(response):
        def fake_get(url, params=None, timeout=None):
            calls.append((url, params))
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(client.requests, "get", fake_get)
        return calls

    return install


def test_search_returns_the_json_of_the_api(answer):
    calls = answer(fake_response(200, b'{"total": 3}'))
    assert client.search({"q": "bart"}) == {"total": 3}
    assert calls == [("http://localhost:8000/search", {"q": "bart"})]


def test_similar_keeps_the_slash_of_the_model_id(answer):
    calls = answer(fake_response(200, b'{"model_id": "a/b c", "similar": []}'))
    assert client.similar("a/b c") == []
    assert calls[0][0].endswith("/similar/a/b%20c")


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (requests.ConnectionError("refus"), "ne répond pas"),
        (requests.Timeout("trop long"), "ne répond pas"),
        (fake_response(429, headers={"Retry-After": "12"}), "dans 12 secondes"),
        (fake_response(503, b'{"detail": "Index absent"}'), "Index absent"),
        (fake_response(500, b"Internal Server Error"), "erreur 500 : pas de détail"),
        # 422 : FastAPI renvoie une liste d'erreurs et non un texte
        (fake_response(422, b'{"detail": [{"msg": "x"}]}'), "erreur 422 : pas de détail"),
    ],
)
def test_every_failure_becomes_a_readable_message(answer, response, message):
    answer(response)
    with pytest.raises(client.ApiProblem, match=message):
        client.search({})
