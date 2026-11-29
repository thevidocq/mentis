"""Level 1 on the answers of the usage campaigns (v0.6.3 and v0.6.4): every wrong answer is flagged and
no correct one is, without any model. Real passages as retrieved, answers as written by the models."""

import json
from pathlib import Path

import pytest

from app.services import answer_check

CASES = json.loads((Path(__file__).parent / "data" / "check_campaign2.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_level1_on_campaign_answers(case):
    passages = {int(k): v for k, v in case["passages"].items()}
    issues = answer_check.level1(case["answer"], [{"n": n} for n in case["cites"]], passages)
    if case["truth"] == "wrong":
        assert issues, f"{case['kind']}: not flagged"
    else:
        assert issues == [], f"{case['kind']}: flagged {issues}"
