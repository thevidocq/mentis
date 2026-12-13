"""0.11.3: level 1 read the second value of a pattern that gives another kind ("un'ora", "2 giorni
lavorativi", "2h30") as that other kind, and broke on it: the whole level 1 of the answer was lost."""

import random

from app.services.answer_check import values


def _keys(text: str) -> list[tuple[str, str]]:
    return [(v.kind, v.key) for v in values.extract(text, passage=True) if v.kind == "duration"]


def test_two_word_durations_in_one_passage():
    assert _keys("Avvisare il CISO entro un'ora e il DPO entro mezz'ora.") == [("duration", "3600"), ("duration", "1800")]


def test_two_business_day_deadlines_and_two_hm():
    assert _keys("Report entro 2 giorni lavorativi, chiusura entro 5 giorni lavorativi.") == [("duration", "B2"), ("duration", "B5")]
    assert _keys("Turno 2h30, pausa 1h15.") == [("duration", "9000"), ("duration", "4500")]


def test_level1_checks_an_answer_whose_passage_has_both():
    passage = "Ransomware: isolare entro un'ora; avvisare il CISO entro mezz'ora; report entro 2 giorni lavorativi e 5 giorni lavorativi."
    issues = values.check("Il CISO va avvisato entro 45 minuti [1].", {1: passage}, [passage])
    assert any(i["text"] == "45 minuti" for i in issues)


def test_no_text_breaks_the_reader():
    words = ["2", "24", "un", "una", "ora", "ore", "h", "min", "giorni", "gg", "-", "–", "entro", "tra", "e", "a", "fino a",
             "P1", "10:00", "8.30", "AM", "business", "days", "giorno", "lavorativo", "lavorativi", "sei", "mesi", "1,5",
             "24/7", "0851112233", "+39", "mezz'ora", "un'ora", "un quarto d'ora", "2h30", "twenty-four", "half an hour"]
    rnd = random.Random(113)
    for _ in range(20000):
        text = " ".join(rnd.choice(words) for _ in range(rnd.randint(2, 10)))
        values.extract(text, passage=True)
        values.extract(text)
