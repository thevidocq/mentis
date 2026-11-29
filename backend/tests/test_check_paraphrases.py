"""Correct paraphrases the new level-1 checks must accept (no model), next to the errors they catch."""

import pytest

from app.services import answer_check

POLICY = ("Accounts are locked after 5 failed attempts within 10 minutes, and unlocked automatically after 30 minutes.\n"
          "If an alert is not acknowledged within 15 minutes, escalate it to the shift lead.\n"
          "Rebooting an OT controller is forbidden before the OT engineer on duty approves it.\n"
          "The SOC may disable a user account without approval only when ransomware is confirmed.")
MATRIX = ("| Role | Name | Phone |\n|---|---|---|\n| Primary | Elena Russo | +39 06 5550 1201 |\n"
          "|  | Paolo Gatti | +39 06 5550 1202 |\n| Backup | Sara Conti | +39 06 5550 1310 |")
RUNBOOK = "Collect memory with this command:\n\n```\nwinpmem.exe --output D:\\evidence\\mem.raw --format raw\n```"


def issues(answer, passage):
    return answer_check.level1(answer, [{"n": 1}], {1: passage})


@pytest.mark.parametrize("answer,passage", [
    ("After 5 failed attempts in 10 minutes the account is locked [1].", POLICY),
    ("Accounts unlock by themselves after 30 minutes [1].", POLICY),
    ("Escalate to the shift lead after 15 minutes if the alert is not acknowledged [1].", POLICY),
    ("Do not reboot an OT controller before the OT engineer on duty approves it [1].", POLICY),
    ("Without approval the SOC may disable an account only when ransomware is confirmed [1].", POLICY),
    ("The primary contact is Elena Russo [1].", MATRIX),
    ("Elena Russo is the primary contact and Sara Conti the backup [1].", MATRIX),
    ("Call Elena Russo on +39 06 5550 1201 [1].", MATRIX),
    ("Matrix [1]:\n\n| Role | Name | Phone |\n|---|---|---|\n| Backup | Sara Conti | 06 5550 1310 |", MATRIX),
    ("Run [1]:\n\n```\nwinpmem.exe --output D:\\evidence\\mem.raw --format raw\n```", RUNBOOK),
    ("The event was seen on 14 October 2026 [1].", "The first event was observed on 2026-10-14."),
    ("Block 2001:db8:4f2a:0:0:0:0:17 [1].", "Block 2001:db8:4f2a::17 at the edge."),
    ("Entro 60 minuti avvisare il cliente [1].", "Il cliente va avvisato entro un'ora."),
])
def test_correct_paraphrases_pass(answer, passage):
    assert issues(answer, passage) == []


@pytest.mark.parametrize("answer,passage,flagged", [
    ("Accounts are locked after 10 failed attempts [1].", POLICY, "10"),
    ("Accounts are unlocked automatically after 10 minutes [1].", POLICY, "10 minutes"),
    ("Rebooting an OT controller is allowed before the OT engineer on duty approves it [1].", POLICY, None),
    ("The SOC may disable a user account without approval whenever ransomware is suspected [1].", POLICY, None),
    ("The primary escalation contact is Sara Conti [1].", MATRIX, "Sara Conti"),
    ("Matrix [1]:\n\n| Role | Name | Phone |\n|---|---|---|\n| Backup | Paolo Gatti | +39 06 5550 1202 |", MATRIX, "Backup"),
    ("Run [1]:\n\n```\nwinpmem.exe --output D:\\evidence\\mem.raw\n```", RUNBOOK, None),
    ("Run [1]:\n\n```\nwinpmem.exe --output raw --format D:\\evidence\\mem.raw\n```", RUNBOOK, None),
    ("The event was seen on 14 November 2026 [1].", "The first event was observed on 2026-10-14.", "14 November 2026"),
    ("Call Paolo Neri [1].", MATRIX, "Paolo Neri"),
])
def test_errors_are_caught(answer, passage, flagged):
    found = issues(answer, passage)
    assert found
    if flagged:
        assert flagged in [i["text"] for i in found]
