"""Compare complete periodic snapshots and queue project-scoped changes."""

from hashlib import sha256
import json
from enum import Enum
from uuid import uuid4

from .reconcile import Change, IssueIdentity, Reconciler


_FORMAT = "ai-squad-monitor-v1"
_EVENT_PREFIX = "monitor-v1:"


class _CursorDefault(Enum):
    CURRENT = 0

# The cursor insert is the last statement of intake's transaction. Retire
# obsolete monitor work there so a losing scan cannot change the queue and
# delivery cannot see a committed cursor with stale revision bindings.
_COALESCE = """
CREATE TRIGGER IF NOT EXISTS monitor_coalesce_v1 AFTER INSERT ON metadata
WHEN NEW.key = 'cursor' AND CASE WHEN json_valid(NEW.value)
    THEN json_extract(NEW.value, '$.format') = 'ai-squad-monitor-v1' ELSE 0 END
BEGIN
    DELETE FROM revisions
    WHERE EXISTS (
        SELECT 1 FROM changes AS change
        WHERE change.item = revisions.item AND change.revision = revisions.revision
          AND change.event GLOB 'monitor-v1:*'
    ) AND NOT EXISTS (
        SELECT 1 FROM json_each(NEW.value, '$.rows') AS current
        WHERE current.key = revisions.item
          AND current.key IN (SELECT value FROM json_each(NEW.value, '$.active'))
          AND json_extract(current.value, '$[1]') = revisions.revision
    );

    -- 2 means withdrawn by inventory, distinct from 0 (acknowledged).
    UPDATE changes SET pending = 2
    WHERE pending = 1 AND event GLOB 'monitor-v1:*' AND NOT EXISTS (
        SELECT 1 FROM json_each(NEW.value, '$.rows') AS current
        WHERE current.key = changes.item
          AND current.key IN (SELECT value FROM json_each(NEW.value, '$.active'))
          AND json_extract(current.value, '$[1]') = changes.revision
    );
END
"""


def _identifier(value: str) -> None:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("snapshot identifiers must be nonempty strings")


def observe(
    store: Reconciler,
    rows: dict[str, tuple[str, str]],
    active: set[str],
    known: set[str],
    *,
    reconcile: set[str],
    expected_cursor: str | None | _CursorDefault = _CursorDefault.CURRENT,
) -> list[str]:
    """Accept a complete snapshot and report newly unknown status names.

    `active` is a subset of `known` status names. On the first scan,
    `reconcile` selects which active items can be queued. Later scans queue
    active additions and changes. Capture `store.cursor()` before fetching
    a page and pass it as `expected_cursor` to discard stale pages.
    This monitor owns the cursor on a store where it is enabled.
    """
    expected = store.cursor()
    if expected_cursor is not _CursorDefault.CURRENT and expected != expected_cursor:
        return []
    for value in active | known | reconcile:
        _identifier(value)
    if not active <= known:
        raise ValueError("active statuses must be known")
    for item, row in rows.items():
        _identifier(item)
        if not isinstance(row, tuple) or len(row) != 2:
            raise ValueError("snapshot rows require a status and revision")
        status, revision = row
        _identifier(status)
        _identifier(revision)

    previous_rows = {}
    previous_active = set()
    previous_unknown = set()
    if expected is not None:
        try:
            snapshot = json.loads(expected)
        except ValueError:
            snapshot = None
        if not isinstance(snapshot, dict) or snapshot.get("format") != _FORMAT:
            raise ValueError("monitor requires ownership of the store cursor")
        previous_rows = snapshot["rows"]
        previous_active = set(snapshot["active"])
        previous_unknown = set(snapshot["unknown"])

    current_active = {item for item, (status, _) in rows.items() if status in active}
    unknown = {status for status, _ in rows.values()} - known
    changes = []
    for item, (status, revision) in sorted(rows.items()):
        prior = previous_rows.get(item)
        if prior is not None and prior[1] == revision and prior[0] != status:
            raise ValueError("status changed without a new revision")
        if item not in current_active:
            continue
        selected = (
            item in reconcile if expected is None
            else item not in previous_active or prior != [status, revision]
        )
        if selected:
            identity = json.dumps([item, revision], ensure_ascii=True).encode()
            event = _EVENT_PREFIX + sha256(identity).hexdigest()
            changes.append(Change(event, IssueIdentity(store.project, item), revision, "reconcile", status))

    cursor = json.dumps({
        "format": _FORMAT,
        "generation": uuid4().hex,
        "rows": rows,
        "active": sorted(current_active),
        "unknown": sorted(unknown),
    }, sort_keys=True)
    with store._transaction() as db:
        db.execute(_COALESCE)
    if not store.intake(expected, cursor, changes):
        return []
    return sorted(unknown - previous_unknown)
