"""0.9.21: the reranker is called in batches; a one-word first question is answered in the user's language."""

from types import SimpleNamespace

import httpx

from app.core.config import get_settings
from app.services import answer, language, reranker


class _Client:
    calls: list = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json=None, timeout=None):
        _Client.calls.append(json)
        if len(json["texts"]) > 32 or any(len(t) > reranker.TEXT_CHARS for t in json["texts"]):
            return httpx.Response(413, request=httpx.Request("POST", url))
        body = [{"index": i, "score": 1 - len(t) / 10000} for i, t in enumerate(json["texts"])]
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))


def test_many_passages_are_reranked_in_batches(monkeypatch):
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")
    monkeypatch.setattr(reranker.httpx, "Client", _Client)
    _Client.calls = []
    texts = [f"passage {i} " + "x" * (i * 50) for i in range(100)] + ["y" * 9000]
    scores = reranker.rerank("Che EDR ha NTR-DC01?", texts)
    assert scores is not None and len(scores) == 101 and all(isinstance(s, float) for s in scores)
    assert [len(c["texts"]) for c in _Client.calls] == [32, 32, 32, 5]
    assert scores[0] > scores[99]  # each batch's indexes map back to the right passage


def test_a_refused_batch_still_falls_back_to_the_search_order(monkeypatch):
    monkeypatch.setattr(get_settings(), "reranker_url", "http://reranker")

    class Refusing(_Client):
        def post(self, url, json=None, timeout=None):
            return httpx.Response(413, request=httpx.Request("POST", url))

    monkeypatch.setattr(reranker.httpx, "Client", Refusing)
    assert reranker.rerank("q", ["a", "b"]) is None


def test_a_one_word_first_question_takes_the_user_s_language():
    italian = ["Chi è il responsabile della sicurezza del cliente e quale numero devo chiamare di notte?",
               "Qual è la procedura da seguire in caso di ransomware sui server di produzione?"]
    assert language.of_texts(italian) == "it"
    db = SimpleNamespace(scalars=lambda stmt: SimpleNamespace(all=lambda: italian))
    chat = SimpleNamespace(id="c1", user_id="u1")
    assert answer._usual_language(db, chat, []) == "it"
    # No earlier questions: the language of the passages found.
    empty = SimpleNamespace(scalars=lambda stmt: SimpleNamespace(all=lambda: []))
    passages = [SimpleNamespace(text="Il reset di KRBTGT va eseguito due volte, a distanza di almeno dieci ore, con l'approvazione del CISO.")]
    assert answer._usual_language(empty, chat, passages) == "it"
