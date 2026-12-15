import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ai_squad.responses import Note, response_pair


class ResponseTest(unittest.TestCase):
    def setUp(self):
        now = datetime(2025, 2, 1, tzinfo=timezone.utc)
        later = now + timedelta(seconds=1)
        self.question = Note("q", "team", now, now)
        self.answer = Note("a", "person", later, later)

    def pair(self, *notes, total=None):
        return response_pair(list(notes), total=len(notes) if total is None else total,
                             requester="team", respondent="person")

    def test_order_independent_and_content_free(self):
        self.assertEqual(self.pair(self.answer, self.question), ("q", "a"))
        self.assertEqual(self.pair(self.question, self.answer), ("q", "a"))

    def test_incomplete_or_ambiguous(self):
        a, q = self.answer, self.question
        self.assertIsNone(self.pair(q))
        self.assertIsNone(self.pair(q, a, total=3))
        self.assertIsNone(self.pair(q, a, replace(a, identifier="more")))
        self.assertIsNone(self.pair(q, replace(a, identifier=q.identifier)))
        self.assertIsNone(self.pair(q, replace(a, created=q.created, updated=q.created)))
        self.assertIsNone(self.pair(q, replace(a, created=a.created.replace(tzinfo=None))))

    def test_wrong_accounts_and_edits(self):
        a, q = self.answer, self.question
        self.assertIsNone(self.pair(replace(q, author="other"), a))
        self.assertIsNone(self.pair(q, replace(a, author="other")))
        self.assertIsNone(self.pair(q, replace(a, updated=a.created+timedelta(seconds=1))))
        self.assertIsNone(self.pair(replace(q, updated=a.created), a))
        self.assertIsNone(response_pair([q, a], total=2, requester="same", respondent="same"))
