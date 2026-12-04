"""Platform search settings, edited by the Super Admin on the Embedding page (0.9.9).

- chat_passages: passages read per answer when the customer sets none, and in "All customers" chats;
- reranker_candidates: how many of the best hybrid-search passages the reranker reads per question;
- planner_mode: when the search planner runs (0.9.19): "automatic" (only when the first search is not
  conclusive), "always" (every question, as before 0.9.19) or "off"; a customer may set its own.

Stored in platform_settings["search"]; the environment (MENTIS_CHAT_PASSAGES,
MENTIS_RERANKER_CANDIDATES) gives the value until the Super Admin saves one.
"""

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import PlatformSetting
from app.models.tenant import CHAT_PASSAGES_RANGE

KEY = "search"
RERANKER_RANGE = (10, 200)  # more makes every question slower on the reranker's CPU
PLANNER_MODES = ("automatic", "always", "off")


def _clamp(v, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(v)))


def get(db: Session) -> dict:
    s = get_settings()
    row = db.get(PlatformSetting, KEY)
    v = dict(row.value) if row and row.value else {}
    # A saved value is kept in its range; the environment's is used as set (as before 0.9.9).
    return {
        "chat_passages": _clamp(v["chat_passages"], *CHAT_PASSAGES_RANGE) if v.get("chat_passages") else s.chat_passages,
        "reranker_candidates": (_clamp(v["reranker_candidates"], *RERANKER_RANGE) if v.get("reranker_candidates")
                                else s.reranker_candidates),
        "planner_mode": v["planner_mode"] if v.get("planner_mode") in PLANNER_MODES else "automatic",
    }


def save(db: Session, chat_passages: int, reranker_candidates: int, planner_mode: str | None = None) -> dict:
    lo, hi = CHAT_PASSAGES_RANGE
    if not lo <= chat_passages <= hi:
        raise ValueError(f"Passages per answer must be {lo} to {hi}.")
    lo, hi = RERANKER_RANGE
    if not lo <= reranker_candidates <= hi:
        raise ValueError(f"Reranker candidates must be {lo} to {hi}.")
    if planner_mode is not None and planner_mode not in PLANNER_MODES:
        raise ValueError(f"Search planning must be one of: {', '.join(PLANNER_MODES)}.")
    value = {"chat_passages": chat_passages, "reranker_candidates": reranker_candidates,
             "planner_mode": planner_mode or get(db)["planner_mode"]}
    row = db.get(PlatformSetting, KEY)
    if row is None:
        db.add(PlatformSetting(key=KEY, value=value))
    else:
        row.value = value
    db.commit()
    return get(db)


def reranker_reads(db: Session, limit: int) -> int:
    """Passages the reranker reads for a question that keeps `limit`: never fewer than kept, so a
    customer reading 50 passages gets 50 reranked ones even if the platform value is lower."""
    return max(limit, get(db)["reranker_candidates"])


def planner_mode(db: Session, tenant_settings: dict | None) -> str:
    """The customer's search planning mode, else the platform's."""
    own = (tenant_settings or {}).get("planner_mode")
    return own if own in PLANNER_MODES else get(db)["planner_mode"]
