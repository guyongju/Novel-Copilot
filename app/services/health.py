from __future__ import annotations

from .. import rules
from .state import HealthState


def run_health(book_id: int) -> dict:
    issues = rules.check_book(book_id)
    persisted = rules.persist_issues(book_id, issues)
    return {"issues": issues, "persisted": persisted, "count": len(persisted)}
