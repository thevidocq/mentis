"""0.10.6: a "not found" sentence naming customers is shown ("Customer #3" is a label, not a number:
the reply was replaced by the English standard text), and may take a line per customer."""

import json

from app.services import answer as answer_mod
from tests.test_chat import _analyst, _provider, _setup
from tests.test_chat import fake_llm as _fake_llm
from tests.test_release_0_10_5 import _ask

fake_llm = _fake_llm


def _not_found(text):
    return json.dumps({"blocks": [{"type": "paragraph", "sentences": [{"text": text}]}],
                       "not_found": True, "followups": [], "title": None})


def test_a_not_found_naming_customers_is_shown(super_admin, fake_llm):
    _provider(super_admin)
    alfa, _ = _setup(super_admin)
    an = _analyst(super_admin)
    fake_llm.reply_override = _not_found("La documentazione di Alfa non contiene i contatti di Customer #2.")
    a = _ask(an, alfa["id"], "Escalate brute force attacks: dammi i contatti di Customer #2")
    assert a["status"] == "not_found" and a["content"].startswith("La documentazione di Alfa")


def test_labels_and_the_questions_values_are_not_unchecked_values():
    q = "Dammi i contatti di Customer #2 e l'host VLX-FS99"
    assert answer_mod._unchecked_values("La documentazione di Customer #3 non contiene i contatti di Customer #2.", q, [], "Customer #3") == []
    assert answer_mod._unchecked_values("VLX-FS99 non è documentato.", q, [], "Customer #3") == []
    assert answer_mod._unchecked_values("Customer #3: chiama il 333 555 0199.", q, [], "Customer #3") != []


def test_a_line_per_customer_is_kept():
    t = "Customer #1: not documented.\nCustomer #2: not documented.\nCustomer #3: not documented."
    assert answer_mod._own_not_found(t) == t
