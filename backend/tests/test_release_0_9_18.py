"""0.9.18: a table cell is read with its column's title and its row's codes; three rules for the checker."""

from app.services.answer_check import judge as judge_mod
from app.services.answer_check import values

SLA = """## Livelli di priorità

| Priorità | Presa in carico | Prima notifica al cliente | Aggiornamenti |
|---|---|---|---|
| P1 | entro 15 minuti | entro 30 minuti | ogni 60 minuti |
| P2 | entro 30 minuti | entro 60 minuti | ogni 4 ore |

## Regole

1. Un P1 va comunicato sempre per telefono: se l'IT Security Manager non risponde entro 15 minuti, chiamare il CISO.
"""


def test_a_value_of_the_right_column_is_not_taken_for_another():
    assert values.check("Un P1 va notificato al cliente entro 30 minuti [1].", {1: SLA}, [SLA]) == []


def test_a_value_of_another_column_is_still_found():
    # 15 minutes is the P1 time to take the case, not to notify the customer.
    issues = values.check("Un P1 va notificato al cliente entro 15 minuti [1].", {1: SLA}, [SLA])
    assert issues and issues[0]["text"] == "15 minuti" and issues[0]["expected"] == "30 minuti"


def test_the_checker_reads_several_passages_other_words_and_one_value_of_a_line():
    s = judge_mod.SYSTEM
    assert "citing several passages is supported when they state its facts together" in s
    assert "the SOC cannot do it on its own" in s
    assert "(a mobile number)" in s
    assert "A person CUSTOMER CONTEXT names" in s
