"""Проверки прикладных задач из статьи и записи."""
import unittest

from engine import ROLE_IDS, TYPE_ROWS, analyze, assess
from match_ranker import estimate
from selection import match_projects, suggest


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.pool = [
            dict(id="a", name="А", roles=["plant"], type="ILE", available=True, skills=["Питч"]),
            dict(id="b", name="Б", roles=["implementer"], type="SEI", available=True),
            dict(id="c", name="В", roles=["plant", "implementer"], type="ESI", available=True),
        ]
        self.requested = ["plant", "implementer"]

    def test_manager_fixes_one_person_then_fills_vacancy_using_reserve(self):
        result = suggest(self.requested, [], self.pool, 2, ["a"])
        best, alternative = result["variants"]
        self.assertEqual(best["members"], ["a", "c"])
        self.assertEqual(alternative["members"], ["a", "b"])
        self.assertEqual(best["covered_roles"], alternative["covered_roles"])
        self.assertEqual(best["rank_model"], "coverage-reserve-1")
        self.assertGreater(best["reserve_estimate"], alternative["reserve_estimate"])
        self.assertAlmostEqual(best["reserve_estimate"], .75, delta=.03)
        self.assertAlmostEqual(alternative["reserve_estimate"], .50, delta=.03)

    def test_core_can_fill_all_places_and_availability_is_enforced(self):
        result = suggest(self.requested, [], self.pool, 2, ["a", "c"])
        self.assertEqual(len(result["variants"]), 1)
        self.pool[0]["available"] = None
        with self.assertRaises(ValueError):
            suggest(self.requested, [], self.pool, 2, ["a"])
        with self.assertRaises(ValueError):
            match_projects("a", self.pool, [])

    def test_bulk_beam_selection_retains_core_and_respects_size(self):
        pool = [dict(self.pool[i % 3], id=str(i)) for i in range(25)]
        result = suggest(self.requested, [], pool, 9, ["24"])
        self.assertEqual(result["method"], "beam")
        for variant in result["variants"]:
            self.assertEqual(len(set(variant["members"])), 9)
            self.assertIn("24", variant["members"])

    def test_reverse_search_free_role_capacity_and_already_joined(self):
        def project(key, members, roles, capacity=None):
            return dict(id=key, name=key, required_roles=roles, required_skills=["питч"],
                        members=members, capacity=capacity)
        projects = [
            project("вакансия", ["b"], self.requested),
            project("занята роль", ["c"], self.requested),
            project("занято место", ["b"], self.requested, 1),
            project("уже в составе", ["a"], self.requested),
            project("только навык", [], []),
        ]
        result = match_projects("a", self.pool, projects)
        self.assertEqual(result["considered"], 5)
        self.assertEqual(result["excluded"], {"already_member":1, "full":1, "no_open_role":1})
        first, second = result["matches"]
        self.assertEqual((first["id"], first["added_roles"], first["added_skills"]),
                         ("вакансия", ["plant"], ["питч"]))
        self.assertEqual(second["id"], "только навык")
        self.assertEqual(first["pairs"][0]["signal"], "complement")
        self.assertTrue(first["question"].endswith("?"))
        self.assertEqual(first["question_model"], "explain-ranker-1")

    def test_project_ranking_uses_network_before_alphabetical_tie(self):
        people = self.pool + [dict(self.pool[1], id="d")]
        projects = [dict(id="plain", name="А", members=["b"], required_roles=self.requested),
                    dict(id="reserve", name="Я", members=["b","d"], required_roles=self.requested)]
        first, second = match_projects("a", people, projects)["matches"]
        self.assertEqual(first["id"], "reserve")
        self.assertGreater(first["reserve_estimate"], second["reserve_estimate"])

    def test_profiles_and_all_256_relation_directions(self):
        flat = assess({r: 2 for r in ROLE_IDS}, {})
        self.assertEqual(flat["roles"], [])
        typed = assess({r: 3 if r in ("plant","monitor") else 1 for r in ROLE_IDS},
                       {a:[v,v] for a,v in zip(("interaction","information","decision","structure"),
                                                (-1,-1,-1,1))})
        self.assertEqual(set(typed["roles"]), {"plant","monitor"})
        self.assertEqual(typed["type"], "ILE")
        pairs = []
        for a,*_ in TYPE_ROWS:
            for b,*_ in TYPE_ROWS:
                pair = analyze([], [dict(self.pool[0], type=a), dict(self.pool[1], type=b)])["pairs"][0]
                self.assertTrue(all(pair[k] for k in ("relation","reverse_relation","strength","risk","question")))
                pairs.append(pair["relation_id"])
        self.assertEqual(len(set(pairs)), 16)
        self.assertEqual(pairs.count("dual"), 16)
        missing = analyze([], [self.pool[0], dict(self.pool[1],type=None)])["pairs"][0]
        self.assertEqual(missing["signal"], "unknown")
        conflict = analyze([], [self.pool[0], self.pool[2]])["pairs"][0]
        self.assertEqual(conflict["signal"], "discuss")

    def test_empty_and_single_member_reserve(self):
        self.assertEqual(estimate(0, 0, 0, 0), 0)
        self.assertEqual(estimate(2, 0, 2, 1), 0)
