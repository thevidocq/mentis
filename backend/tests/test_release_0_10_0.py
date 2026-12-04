"""0.10.0: each finding of the check carries its place in the answer; the chat underlines it there."""

from app.services import answer_check, answer_format as fmt
from app.services.answer_check import placement, units as units_mod

B, S, R = fmt.Block, fmt.Sentence, fmt.Row

BLOCKS = [
    B("paragraph", [S("Il CISO di Customer #2 è Laura Bianchi.", [2]), S("Il numero è 02 5550 1101.", [2])]),
    B("table", columns=["Cliente", "CISO", "Cellulare"],
      rows=[R(["Customer #2", "Laura Bianchi", "+39 02 5550 1101"], [2]), R(["Customer #3", "Marco Bellandi", "333 555 0101"], [1])]),
]


def test_render_says_where_each_piece_is():
    text, spans = fmt.render_spans(BLOCKS)
    assert text == fmt.render(BLOCKS)
    assert text[slice(*spans["b0s0"])] == "Il CISO di Customer #2 è Laura Bianchi"
    assert text[slice(*spans["b1r0c2"])] == "+39 02 5550 1101"
    assert text[slice(*spans["b1hc1"])] == "CISO"


def test_units_know_their_place():
    units = units_mod.from_blocks(BLOCKS)
    assert [u.at for u in units] == ["b0s0", "b0s1", "b1h", "b1r0", "b1r1"]


def test_a_row_finding_is_underlined_on_its_row_not_on_the_customer_name():
    content = fmt.render(BLOCKS) + "\n\nOpen: [INC1](https://x)"
    stmt = {"level": [2], "kind": "statement", "text": "Customer #2", "statement": "row", "at": "b1r0", "reason": "landline"}
    value = {"level": [1], "kind": "value", "text": "02 5550 1101", "statement": "s", "at": "b0s1"}
    out = placement.place([stmt, value], fmt.dump(BLOCKS), content)
    assert [content[a:e] for a, e in out[0]["spans"]] == ["Customer #2", "Laura Bianchi", "+39 02 5550 1101"]
    # The value inside its own sentence, not the same number in the table.
    (a, e), = out[1]["spans"]
    assert content[a:e] == "02 5550 1101" and a < content.index("|")


def test_a_value_in_a_row_is_underlined_in_its_cell():
    content = fmt.render(BLOCKS)
    i = {"level": [1], "kind": "value", "text": "333 555 0101", "at": "b1r1"}
    (a, e), = placement.place([i], fmt.dump(BLOCKS), content)[0]["spans"]
    assert content[a:e] == "333 555 0101"


def test_no_spans_when_the_text_is_not_the_rendered_blocks():
    i = {"level": [1], "kind": "value", "text": "x", "at": "b0s0"}
    assert "spans" not in placement.place([i], fmt.dump(BLOCKS), "another text")[0]


def test_level_1_and_the_public_check_carry_the_place():
    units = units_mod.from_blocks(BLOCKS)
    content = fmt.render(BLOCKS)
    issues = answer_check.level1(content, [{"n": 1}, {"n": 2}], {1: "Marco Bellandi 333 555 0101", 2: "Laura Bianchi telefono"},
                                 units=units)
    assert issues and all(i.get("at") for i in issues if i["kind"] in ("value", "uncited", "statement"))
    shown = answer_check.public({"level2": "ok", "issues": issues, "blocks": fmt.dump(BLOCKS)}, content=content)
    assert all(i.get("spans") for i in shown["issues"] if i.get("at"))
    assert "blocks" not in shown
