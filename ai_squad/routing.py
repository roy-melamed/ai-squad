"""Project-neutral routing for verified work observations."""

from typing import Literal


def _label(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def route(
    *,
    stage: str,
    owner: str,
    active: set[str],
    roles: set[str],
    human: set[str],
    verified: bool,
    dependencies_ready: bool,
    held: bool,
    unresolved: bool,
    busy: bool,
) -> Literal["active", "assessment"] | None:
    """Classify work in a configured active technical stage.

    Pass unresolved for receipts held by an external worker system. An
    assessment permits a read-only notification to the verified coordinator.
    For uncertain deliveries in the cycle's own ledger, use its readback
    callback. The caller supplies current project evidence for every flag.
    """
    if not all(type(flag) is bool for flag in (verified, dependencies_ready, held, unresolved, busy)):
        return None
    if held or busy or not verified or not dependencies_ready:
        return None
    if not _label(stage) or not _label(owner):
        return None
    if not all(
        isinstance(group, (set, frozenset)) and all(_label(label) for label in group)
        for group in (active, roles, human)
    ):
        return None
    if owner not in roles or stage not in active or stage in human:
        return None
    if unresolved:
        return "assessment"
    return "active"
