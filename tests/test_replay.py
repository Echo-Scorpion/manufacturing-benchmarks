import tempfile
import unittest
from pathlib import Path


class HandoffTests(unittest.TestCase):
    def test_500_recovery(self):
        from mfgbench.replay import run_history

        with tempfile.TemporaryDirectory() as folder:
            frames = run_history(Path(folder) / "stock.sqlite")
        result = {f["event"]: f for f in frames}
        fresh = result["fresh"]["rows"]
        self.assertEqual(len(fresh), 500)
        self.assertIsNone(fresh[1]["on_hand"])
        self.assertNotIn("on_hand", fresh[2])
        self.assertEqual(result["turn"]["rows"][0]["part"], "0501")
        self.assertEqual(result["confirmed"]["rows"], fresh)
        self.assertEqual(result["interrupted"]["effects"], 1)
        self.assertEqual(result["interrupted"]["revision"], 10)
        self.assertTrue(result["interrupted"]["pending"])
        self.assertEqual(result["recovered"]["revision"], 11)
        expected = dict(fresh[1], on_hand="3.000000", decision="covered")
        for event in ("recovered", "late", "stale", "reopened"):
            self.assertEqual(result[event]["effects"], 1)
            self.assertEqual(result[event]["rows"], [fresh[0], expected, *fresh[2:]])
        self.assertEqual(result["revoked"]["rows"], [])

    def test_guard(self):
        from mfgbench.replay import run_history, expected_history
        from mfgbench.audit import compare

        observed = run_history()
        wanted = expected_history()
        self.assertEqual(compare(wanted, observed), None)
        next(f for f in observed if f["event"] == "late")["rows"][1]["decision"] = "short"
        error = compare(wanted, observed)
        self.assertEqual((error["expected"], error["actual"]), ("covered", "short"))
        self.assertTrue(error["path"].endswith("rows[1].decision"))
