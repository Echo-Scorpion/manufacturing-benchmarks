import unittest
from copy import deepcopy
from mfgbench.audit import require_equal
from mfgbench.jsonio import load_json
from mfgbench.replay import CASES
from mfgbench.ledger import ledger, sqlite_ledger, sqlite_bom, sqlite_queue

CASE = load_json((CASES / "stock-history-017.json").read_bytes())


class MultipleModels(unittest.TestCase):
    def test_effective_history(self):
        for read in (ledger, sqlite_ledger):
            inputs = deepcopy(CASE["input"])
            require_equal(CASE["expected"], read(**inputs))
            self.assertEqual(inputs, CASE["input"])
            inputs["postings"][3][5] = 7
            with self.assertRaises(ValueError):
                read(**inputs)

    def test_reversals(self):
        for change in ([6, 5, -3], [6, 6, "09"], [6, 4, "B"], [7, 3, 7], [5, 5, True]):
            for read in (ledger, sqlite_ledger):
                data = deepcopy(CASE["input"])
                i, k, value = change
                data["postings"][i][k] = value
                with self.assertRaises(ValueError):
                    read(**data)
        for read in (ledger, sqlite_ledger):
            data = deepcopy(CASE["input"])
            data["postings"].append(["W", "07", 2, 9, "A", -2, "04"])
            with self.assertRaises(ValueError):
                read(**data)

    def test_sql_explosion_and_fifo(self):
        for case in load_json((CASES / "families.json").read_bytes()):
            query = {"bom-revisions": sqlite_bom, "skewed-demand": sqlite_queue}.get(case["id"])
            if query:
                require_equal(case["expected"], query(**case["input"]))

    def test_no_cycle_or_phantom_leaf(self):
        for child in ("A", "B"):
            with self.assertRaises(ValueError):
                sqlite_bom([["A", 1, {child: 1}], ["B", 8, {"X": 1}]], [["j", 1, "A", 1]])
