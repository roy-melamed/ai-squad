from itertools import product
import unittest

from ai_squad.review import next_step


class ReviewStepTests(unittest.TestCase):
    def step(self, **overrides):
        facts = dict(
            authorized=True, verified=True, held=False,
            coordinator="lead", reviewer="review role", author="contributor",
            order="missing", review="missing", report="missing",
        )
        return next_step(**(facts | overrides))

    def test_only_exact_receipt_combinations_advance(self):
        allowed = {
            ("missing", "missing", "missing"): "order",
            ("ordered", "missing", "missing"): "review",
            ("ordered", "passed", "missing"): "report",
            ("ordered", "blocked", "missing"): "report",
        }
        orders = ("missing", "ordered", "uncertain", "completed", "Ordered", "")
        reviews = ("missing", "passed", "blocked", "failed", "uncertain", "Passed", "")
        reports = ("missing", "reported", "uncertain", "completed", " missing", "")
        for states in product(orders, reviews, reports):
            with self.subTest(states=states):
                order, review, report = states
                self.assertEqual(self.step(order=order, review=review, report=report),
                                 allowed.get(states))

    def test_authorization_verification_and_holds_fail_closed_at_each_step(self):
        for states in (
            {}, {"order": "ordered"}, {"order": "ordered", "review": "passed"},
            {"order": "ordered", "review": "blocked"},
        ):
            for field, values in (
                ("authorized", (False, 1, "true", None)),
                ("verified", (False, 1, "true", None)),
                ("held", (True, 0, "false", None)),
            ):
                for value in values:
                    with self.subTest(states=states, field=field, value=value):
                        self.assertIsNone(self.step(**states, **{field: value}))

    def test_requires_three_distinct_canonical_roles(self):
        for roles in (
            {"coordinator": "contributor"}, {"reviewer": "contributor"}, {"reviewer": "lead"},
        ):
            with self.subTest(roles=roles):
                self.assertIsNone(self.step(**roles))
        for field, value in product(
            ("coordinator", "reviewer", "author"),
            ("", " ", " lead", "lead ", "line\nbreak", "invalid\0", [], None),
        ):
            with self.subTest(field=field, value=value):
                self.assertIsNone(self.step(**{field: value}))

    def test_malformed_states_do_not_match(self):
        class StringSubclass(str):
            pass

        for field, value in product(
            ("order", "review", "report"), (None, [], {}, 0, b"missing", StringSubclass("missing")),
        ):
            with self.subTest(field=field, value=value):
                self.assertIsNone(self.step(**{field: value}))


if __name__ == "__main__":
    unittest.main()
