"""0.9.20: the rule on linking live records is sent only when the answer has live records."""

from app.services import prompts


def test_without_live_records_the_model_is_not_told_to_link_values():
    rules = prompts.system_prompt(followups=True, title=False, live=False)
    assert "Markdown link" not in rules and "kind=\"live\"" not in rules
    assert "never attach one to a host" in rules and "{rule5}" not in rules


def test_with_live_records_each_record_is_linked():
    rules = prompts.system_prompt(followups=True, title=False, live=True)
    assert "write its identifier in the statement as a Markdown link" in rules
    assert prompts.SYSTEM_RULES.startswith("You are Mentis") and "{rule5}" not in prompts.SYSTEM_RULES
