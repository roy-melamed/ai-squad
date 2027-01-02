"""Durable reconciliation for a trusted, project-scoped periodic scanner."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import json
import os
import sqlite3
from typing import Callable, Iterable, Iterator, Literal
from uuid import uuid4


@dataclass(frozen=True)
class ProjectIdentity:
    site: str
    project: str
    repository: str
    root: str


@dataclass(frozen=True)
class IssueIdentity:
    project: ProjectIdentity
    item: str


@dataclass(frozen=True)
class SessionIdentity:
    project: ProjectIdentity
    role: str
    session: str
    terminal: str = ""


@dataclass(frozen=True)
class Change:
    event: str
    issue: IssueIdentity
    revision: str
    kind: str
    payload: str


@dataclass(frozen=True)
class Operation:
    issue: IssueIdentity
    action: str
    revision: str
    # Include the request ID or workflow generation when applicable.
    generation: str = ""


@dataclass(frozen=True)
class Reservation:
    id: str
    operation: Operation
    event: str
    approval: str
    target: SessionIdentity
    expected_source: str = ""
    binding_version: int = 0


@dataclass(frozen=True)
class Eligibility:
    """Fresh adapter readback after all applicable policy checks pass."""

    target: SessionIdentity
    approval: str
    source: str = ""


@dataclass(frozen=True)
class Confirmation:
    reservation: str
    target: SessionIdentity
    native_id: str
    evidence: str


State = Literal["reserved", "sending", "held", "received", "settled"]


def _encode(record: object) -> str:
    return json.dumps(asdict(record), sort_keys=True, separators=(",", ":"))


def _reservation(raw: str) -> Reservation:
    data = json.loads(raw)
    operation = data.pop("operation")
    issue = operation.pop("issue")
    issue["project"] = ProjectIdentity(**issue["project"])
    target = data.pop("target")
    target["project"] = ProjectIdentity(**target["project"])
    return Reservation(
        operation=Operation(issue=IssueIdentity(**issue), **operation),
        target=SessionIdentity(**target),
        **data,
    )


class Reconciler:
    """Open one private SQLite store per project identity."""

    def __init__(self, path: str | os.PathLike[str], project: ProjectIdentity):
        self.path = os.path.abspath(path)
        self.project = project
        # SQLite and its sidecars belong in an adapter-owned private directory.
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._transaction() as db:
            for sql in (
                "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)",
                """CREATE TABLE IF NOT EXISTS changes (
                       event TEXT PRIMARY KEY, item TEXT, revision TEXT, body TEXT,
                       pending INTEGER NOT NULL DEFAULT 1)""",
                """CREATE TABLE IF NOT EXISTS revisions (
                       item TEXT PRIMARY KEY, revision TEXT)""",
                """CREATE TABLE IF NOT EXISTS findings (
                       subject TEXT, reason TEXT, PRIMARY KEY (subject, reason))""",
                """CREATE TABLE IF NOT EXISTS operations (
                       id TEXT PRIMARY KEY, key TEXT UNIQUE, body TEXT, state TEXT,
                       receipt TEXT, result TEXT)""",
                """CREATE TABLE IF NOT EXISTS reservation_rebinds (
                       id TEXT, version INTEGER, previous TEXT, replacement TEXT,
                       PRIMARY KEY (id, version))""",
            ):
                db.execute(sql)
            identity = _encode(project)
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('project', ?)", (identity,))
            if db.execute("SELECT value FROM metadata WHERE key = 'project'").fetchone()[0] != identity:
                raise ValueError("store belongs to a different project")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def cursor(self) -> str | None:
        with self._transaction() as db:
            row = db.execute("SELECT value FROM metadata WHERE key = 'cursor'").fetchone()
            return row[0] if row else None

    def intake(self, expected: str | None, cursor: str, changes: Iterable[Change]) -> bool:
        """Commit an ordered page and its cursor together, using cursor compare-and-set."""
        with self._transaction() as db:
            row = db.execute("SELECT value FROM metadata WHERE key = 'cursor'").fetchone()
            if (row[0] if row else None) != expected:
                return False
            for change in changes:
                self._check_issue(change.issue)
                body = _encode(change)
                row = db.execute("SELECT body, pending FROM changes WHERE event = ?", (change.event,)).fetchone()
                if row:
                    if row[0] != body:
                        raise ValueError("conflicting event identity")
                    if row[1] != 2:
                        continue
                    # Restore withdrawn work only when no attempt reached transport.
                    if db.execute("""SELECT 1 FROM operations WHERE state != 'reserved'
                                      AND json_extract(body, '$.event') = ?""",
                                  (change.event,)).fetchone():
                        continue
                    db.execute("UPDATE changes SET pending=1 WHERE event=?", (change.event,))
                else:
                    db.execute(
                        "INSERT INTO changes (event, item, revision, body) VALUES (?, ?, ?, ?)",
                        (change.event, change.issue.item, change.revision, body),
                    )
                db.execute(
                    "INSERT OR REPLACE INTO revisions VALUES (?, ?)",
                    (change.issue.item, change.revision),
                )
            db.execute("INSERT OR REPLACE INTO metadata VALUES ('cursor', ?)", (cursor,))
            return True

    def pending(self) -> list[Change]:
        with self._transaction() as db:
            rows = db.execute("SELECT body FROM changes WHERE pending = 1 ORDER BY rowid").fetchall()
        changes = []
        for (raw,) in rows:
            data = json.loads(raw)
            data["issue"] = IssueIdentity(self.project, data["issue"]["item"])
            changes.append(Change(**data))
        return changes

    def acknowledge(self, event: str) -> None:
        with self._transaction() as db:
            db.execute("UPDATE changes SET pending = 0 WHERE event = ?", (event,))

    def report_unknown(self, subject: str, reason: str) -> bool:
        """Return true once per unresolved subject and reason."""
        with self._transaction() as db:
            return bool(db.execute("INSERT OR IGNORE INTO findings VALUES (?, ?)", (subject, reason)).rowcount)

    def resolve_unknown(self, subject: str, reason: str) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM findings WHERE subject = ? AND reason = ?", (subject, reason))

    def _check_issue(self, issue: IssueIdentity) -> None:
        if issue.project != self.project or not issue.item:
            raise ValueError("issue must identify work in this project")

    def reserve(
        self, operation: Operation, *, event: str, approval: str,
        target: SessionIdentity, expected_source: str = "",
    ) -> Reservation:
        self._check_issue(operation.issue)
        if target.project != self.project or not all((
            target.role, target.session, approval, operation.action, operation.revision,
        )):
            raise ValueError("incomplete or foreign reservation binding")
        key = _encode(operation)
        with self._transaction() as db:
            row = db.execute("SELECT body FROM operations WHERE key = ?", (key,)).fetchone()
            if row:
                existing = _reservation(row[0])
                proposed = replace(existing, event=event, approval=approval, target=target,
                                   expected_source=expected_source)
                if existing != proposed:
                    raise ValueError("conflicting reservation evidence")
                return existing
            event_row = db.execute("SELECT item, revision FROM changes WHERE event = ?", (event,)).fetchone()
            if event_row != (operation.issue.item, operation.revision):
                raise ValueError("event does not match operation")
            reservation = Reservation(uuid4().hex, operation, event, approval, target, expected_source)
            db.execute(
                "INSERT INTO operations (id, key, body, state) VALUES (?, ?, ?, 'reserved')",
                (reservation.id, key, _encode(reservation)),
            )
            return reservation

    def rebind(
        self, reservation: Reservation, target: SessionIdentity,
        check: Callable[[Reservation], Eligibility | None],
    ) -> Reservation | None:
        """Replace an unsent target after verified discovery, with an audit trail."""
        if (target.project != self.project or target.role != reservation.target.role
                or not target.session.strip()
                or (reservation.target.terminal and not target.terminal.strip())
                or target == reservation.target):
            return None
        with self._transaction() as db:
            row = db.execute(
                "SELECT body FROM operations WHERE id = ? AND state = 'reserved'",
                (reservation.id,),
            ).fetchone()
            if row is None or _reservation(row[0]) != reservation:
                return None
            updated = replace(reservation, target=target,
                              binding_version=reservation.binding_version + 1)
            expected = Eligibility(target, reservation.approval, reservation.expected_source)
            if check(updated) != expected:
                return None
            body = _encode(updated)
            db.execute("INSERT INTO reservation_rebinds VALUES (?, ?, ?, ?)",
                       (updated.id, updated.binding_version, row[0], body))
            db.execute("UPDATE operations SET body = ? WHERE id = ?", (body, updated.id))
            return updated

    def active(self) -> list[tuple[Reservation, State]]:
        with self._transaction() as db:
            rows = db.execute(
                "SELECT body, state FROM operations WHERE state != 'settled' ORDER BY rowid"
            ).fetchall()
        return [(_reservation(body), state) for body, state in rows]

    def hold_uncertain(self, reservation: Reservation) -> bool:
        """Mark a possibly delivered operation for readback only."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT body FROM operations WHERE id = ? AND state = 'sending'",
                (reservation.id,),
            ).fetchone()
            if row is None or _reservation(row[0]) != reservation:
                return False
            db.execute("UPDATE operations SET state = 'held' WHERE id = ?", (reservation.id,))
            return True

    def deliver(
        self,
        reservation: Reservation,
        check: Callable[[Reservation], Eligibility | None],
        send: Callable[[Reservation], None],
    ) -> bool:
        """Claim a single send after a fresh gate check. Exceptions leave a hold."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT body FROM operations WHERE id = ? AND state = 'reserved'",
                (reservation.id,),
            ).fetchone()
            if row is None or _reservation(row[0]) != reservation:
                return False
            operation = reservation.operation
            current = db.execute(
                "SELECT revision FROM revisions WHERE item = ?", (operation.issue.item,)
            ).fetchone()
            if current != (operation.revision,):
                return False
            if db.execute(
                """SELECT 1 FROM operations
                   WHERE state IN ('sending', 'held', 'received')
                   AND json_extract(key, '$.issue.item') = ? LIMIT 1""",
                (operation.issue.item,),
            ).fetchone():
                return False
            expected = Eligibility(reservation.target, reservation.approval, reservation.expected_source)
            if check(reservation) != expected:
                return False
            db.execute("UPDATE operations SET state = 'sending' WHERE id = ?", (reservation.id,))
        try:
            send(reservation)
        except BaseException:
            self.hold_uncertain(reservation)
            raise
        return True

    def confirm_receipt(
        self, confirmation: Confirmation, verify: Callable[[Reservation, Confirmation], bool],
    ) -> bool:
        return self._confirm(confirmation, verify, completion=False)

    def confirm_completion(
        self, confirmation: Confirmation, verify: Callable[[Reservation, Confirmation], bool],
    ) -> bool:
        return self._confirm(confirmation, verify, completion=True)

    def _confirm(
        self, confirmation: Confirmation, verify: Callable[[Reservation, Confirmation], bool],
        *, completion: bool,
    ) -> bool:
        with self._transaction() as db:
            row = db.execute(
                "SELECT body, state, receipt, result FROM operations WHERE id = ?",
                (confirmation.reservation,),
            ).fetchone()
            if row is None:
                return False
            body, state, receipt, result = row
            reservation = _reservation(body)
            if confirmation.target != reservation.target or not confirmation.native_id or not confirmation.evidence:
                return False
            encoded = _encode(confirmation)
            previous = result if completion else receipt
            if previous is not None:
                return previous == encoded
            allowed = ("received",) if completion else ("sending", "held")
            if state not in allowed or not verify(reservation, confirmation):
                return False
            if completion:
                if json.loads(receipt)["native_id"] != confirmation.native_id:
                    return False
                db.execute(
                    "UPDATE operations SET state = 'settled', result = ? WHERE id = ?",
                    (encoded, reservation.id),
                )
            else:
                db.execute(
                    "UPDATE operations SET state = 'received', receipt = ? WHERE id = ?",
                    (encoded, reservation.id),
                )
            return True
