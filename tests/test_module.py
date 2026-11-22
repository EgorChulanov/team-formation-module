"""Offline checks for the sample project, pair relations and built-in network."""
import os
import unittest
from unittest.mock import patch
from engine import analyze, assess
from selection import suggest
from server import explain_request


class ProjectExample(unittest.TestCase):
    def setUp(self):
        self.members = [
            dict(id="a", name="А", roles=["plant"], type="ILE", available=True),
            dict(id="b", name="Б", roles=["implementer"], type="SEI", available=True),
            dict(id="c", name="В", roles=["monitor"], type="ESI", available=True),
        ]
        self.roles = ["plant", "implementer", "monitor"]

    def test_same_coverage_different_needs(self):
        left = analyze(self.roles, self.members[:2])
        right = analyze(self.roles, self.members[::2])
        self.assertEqual(left["coverage"]["covered"], 2)
        self.assertEqual(right["coverage"]["covered"], 2)
        self.assertEqual(left["missing_roles"], ["monitor"])
        self.assertEqual(right["missing_roles"], ["implementer"])
        self.assertNotEqual(left["pairs"][0]["relation"], right["pairs"][0]["relation"])

    def test_team_review_distinguishes_role_owners_and_all_relationships(self):
        team = [self.members[0], dict(self.members[1], roles=["plant", "implementer"]),
                dict(self.members[2], type=None, available=None)]
        review = analyze(["plant", "implementer", "monitor"], team)["team_review"]
        self.assertEqual(review["role_balance"], {
            "backed_up": ["plant"], "single_owner": ["implementer"], "uncovered": ["monitor"],
        })
        self.assertEqual(review["communication"], {
            "total": 3, "known": 1, "unknown": 2, "complement": 1, "discuss": 0, "other": 0,
        })

    def test_empty_team_has_no_relationships(self):
        review = analyze(["plant"], [])["team_review"]
        self.assertEqual(review["role_balance"]["uncovered"], ["plant"])
        self.assertEqual(sum(review["communication"].values()), 0)

    def test_selection_requires_confirmed_availability(self):
        self.members[2]["available"] = None
        result = suggest(self.roles, [], self.members, 2)
        self.assertEqual(result["variants"][0]["members"], ["a", "b"])

    def test_incomplete_assessment(self):
        result = assess({}, {})
        self.assertIsNone(result["type"])
        self.assertEqual(len(result["candidates"]), 16)

    @patch.dict(os.environ, {"TEAM_MODULE_LLM": "off"})
    def test_built_in_network_without_language_model(self):
        report = explain_request({"members": self.members[:2], "required_roles": self.roles})
        self.assertEqual(report["mode"], "local-neural")
        self.assertEqual(report["discussion"]["mode"], "ranked")
        self.assertTrue(report["insights"])


if __name__ == "__main__":
    unittest.main()
