"""Identify a human response for coordinator review. Never grants execution."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Note:
    identifier: str
    author: str
    created: datetime
    updated: datetime


def response_pair(notes: list[Note], *, total: int, requester: str,
                  respondent: str) -> tuple[str, str] | None:
    """Return the last unedited request and answer on one verified item.

    The adapter supplies the complete discussion, current human responsibility
    and trusted account IDs. No natural language is interpreted here. An answer
    can be a refusal, a question or a change of direction.
    """
    if (type(total) is not int or total != len(notes) or total < 2
            or not requester or not respondent or requester == respondent):
        return None
    ids = set()
    for note in notes:
        if (not isinstance(note.identifier, str) or not note.identifier.strip()
                or note.identifier in ids or not note.author
                or note.created.utcoffset() is None or note.updated.utcoffset() is None
                or note.updated < note.created):
            return None
        ids.add(note.identifier)
    ordered = sorted(notes, key=lambda n: n.created)
    request, answer = ordered[-2:]
    if (request.author != requester or answer.author != respondent
            or request.created >= answer.created
            or request.created != request.updated or answer.created != answer.updated
            or any(n.updated >= request.created for n in ordered[:-2])):
        return None
    return request.identifier, answer.identifier
