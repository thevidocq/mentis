"""0.7.13: the sentence saying what the documentation does not cover is marked by the model.

"Nella documentazione di Customer #2 non risulta il nome Marco Ferri." was flagged "No source cited":
level 1 knew such sentences only from a list of wordings ("non è indicato", "la documentazione non"),
and "Nella documentazione ... non risulta" was not in it. The answer now marks it ("missing": true).
"""

from app.services import answer_check, prompts
from app.services import answer_format as fmt
from app.services.answer_check import units as units_mod

PASSAGES = {3: "Service Manager: Giulia Marino, tel. +39 02 5550 1188"}
CITATIONS = [{"n": 3, "tenant": "Customer #2"}]


def _check(sentences):
    reply = fmt.parse('{"blocks": [{"type": "paragraph", "sentences": %s}], "not_found": false}' % sentences)
    us = units_mod.from_blocks(reply.blocks)
    return reply.blocks, us, answer_check.level1(fmt.render(reply.blocks), CITATIONS, PASSAGES, units=us)


def test_a_marked_missing_sentence_needs_no_source():
    blocks, us, issues = _check('[{"text": "Nella documentazione di Customer #2 non risulta il nome Marco Ferri.", "missing": true},'
                                ' {"text": "Il Service Manager è Giulia Marino.", "cite": [3]}]')
    assert blocks[0].sentences[0].missing and us[0].missing
    assert issues == []


def test_without_the_mark_the_same_sentence_is_uncited():
    _, us, issues = _check('[{"text": "Nella documentazione di Customer #2 non risulta il nome Marco Ferri."},'
                           ' {"text": "Il Service Manager è Giulia Marino.", "cite": [3]}]')
    assert not us[0].missing and issues  # it borrows the next sentence's source, which lacks the name


def test_the_mark_does_not_hide_an_invented_value():
    """A value in a "missing" sentence must still be in the answer's sources."""
    _, _, issues = _check('[{"text": "Per Marco Ferri, +39 02 9999 0000, non risulta altro.", "missing": true},'
                          ' {"text": "Il Service Manager è Giulia Marino.", "cite": [3]}]')
    assert [i["kind"] for i in issues] == ["uncited"]


def test_a_cited_sentence_is_never_missing():
    reply = fmt.parse('{"blocks": [{"type": "paragraph", "sentences": [{"text": "Il SM è Giulia Marino.", "cite": [3], "missing": true}]}]}')
    assert reply.blocks[0].sentences[0].missing is False


def test_the_mark_survives_the_replay_copy():
    reply = fmt.parse('{"blocks": [{"type": "paragraph", "sentences": [{"text": "Non è documentato.", "missing": true}]}]}')
    assert fmt.load(fmt.dump(reply.blocks))[0].sentences[0].missing is True
    old = [{"type": "paragraph", "sentences": [{"text": "x", "cite": [1]}]}]  # stored before 0.7.13
    assert fmt.load(old)[0].sentences[0].missing is False


def test_the_model_is_asked_to_mark_it():
    assert 'Mark that sentence with "missing": true and no "cite"' in prompts.SYSTEM_RULES
    assert '{"text": "<what is not documented>", "missing": true}' in prompts.SYSTEM_RULES
