"""Classify the next step of an independently authorized offline review."""

from typing import Literal


def next_step(
    *,
    authorized: bool,
    verified: bool,
    held: bool,
    coordinator: str,
    reviewer: str,
    author: str,
    order: str,
    review: str,
    report: str,
) -> Literal["order", "review", "report"] | None:
    """Return the next step from exact, adapter-verified receipt states.

    The adapter binds authorization, roles and native receipts to the current
    project and exact operation and revision before calling this function.
    """
    if authorized is not True or verified is not True or held is not False:
        return None

    roles = (coordinator, reviewer, author)
    if not all(
        type(role) is str and role and role == role.strip() and role.isprintable()
        for role in roles
    ) or len(set(roles)) != len(roles):
        return None

    if not all(type(state) is str for state in (order, review, report)) or report != "missing":
        return None
    if order == "missing" and review == "missing":
        return "order"
    if order == "ordered":
        if review == "missing":
            return "review"
        if review in ("passed", "blocked"):
            return "report"
    return None
