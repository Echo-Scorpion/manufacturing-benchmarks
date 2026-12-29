import unittest
from pathlib import Path
from mfgbench.audit import require_equal
from mfgbench.jsonio import load_json

CASES = load_json(
    (Path(__file__).resolve().parents[1] / "mfgbench/cases/families.json").read_bytes()
)


class DomainCases(unittest.TestCase):
    def test_reviewed_answers(self):
        from mfgbench.families import solve

        for case in CASES:
            with self.subTest(case=case["id"]):
                require_equal(case["expected"], solve(case["id"], case["input"]))

    def test_cycle(self):
        from mfgbench.families import solve

        case = dict(versions=[["A", 1, {"B": 1}], ["B", 1, {"A": 1}]], orders=[["J1", 1, "A", 1]])
        with self.assertRaisesRegex(ValueError, "cycle"):
            solve("bom-revisions", case)

    def test_no_future_revision_or_conflicting_move(self):
        from mfgbench.families import solve

        with self.assertRaisesRegex(ValueError, "effective"):
            solve("bom-revisions", dict(versions=[["A", 2, {"C": 4}]], orders=[["x", 1, "A", 1]]))
        with self.assertRaisesRegex(ValueError, "conflict"):
            solve(
                "stock-history",
                dict(
                    opening={"A": 1, "T": 0, "B": 0},
                    moves=[["r", None, "A", 1], ["r", None, "B", 1]],
                ),
            )
