import subprocess
import tempfile
import unittest
from pathlib import Path

from mfgbench.jsonio import load_json
from mfgbench.scale import run_scale, scale_recipe
from tests import requires_node


class LargeReplay(unittest.TestCase):
    def test_reviewed_small_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export"
            report = run_scale(scale_recipe(5, 10, 2, 1), directory=path)
            initial, events, final = [
                [load_json(x) for x in (path / (key + ".ndjson")).read_bytes().splitlines()]
                for key in ("initial", "events", "final")
            ]
            with self.assertRaises(FileExistsError):
                run_scale(scale_recipe(5, 10, 2, 1), directory=path)
        self.assertEqual([1, 1, 2, 2, 3], [p for p, r in initial])
        self.assertEqual(
            initial[0][1],
            dict(
                part="0000001",
                job="J0000001",
                label="Plate",
                required=2,
                on_hand="-2.500000",
                decision="short",
            ),
        )
        self.assertIsNone(initial[1][1]["on_hand"])
        self.assertNotIn("on_hand", initial[2][1])
        self.assertEqual(initial[3][1]["on_hand"], "0.000000")
        self.assertEqual(
            report["before"],
            dict(known_micro=3500000, covered=1, short=2, unknown=2, absent=1, nulls=1),
        )
        self.assertEqual(events[0][:6], [1, 10, "0000003", "0.500002", "applied", 11])
        self.assertEqual(events[0][6]["decision"], "short")
        self.assertEqual(events[-2][4:6], ["stale", 18])
        self.assertEqual(events[-1][4:6], ["recovered", 18])
        self.assertEqual(events[-1][:4], events[7][:4])
        self.assertEqual(events[-1][6], final[4][1])
        self.assertEqual(report["revision"], 18)
        self.assertEqual(report["outcomes"], dict(applied=8, stale=1, recovered=1))
        self.assertEqual(run_scale(scale_recipe(5, 10, 2, 1)), report)

    def test_empty_and_bounds(self):
        a = run_scale(scale_recipe(1, 0, 1, 0))
        self.assertEqual(a["streams"]["initial"], a["streams"]["final"])
        for args in ((0, 0, 1, 0), (10, 0, 0, 0), (1, True, 1, 1), (1, 1, 1, 65536)):
            with self.assertRaises(ValueError):
                scale_recipe(*args)

    @requires_node
    def test_cross_language(self):
        script = Path(__file__).resolve().parents[1] / "ports/scale.mjs"
        for args in [(1, 20, 1, 0), (5, 10, 2, 1), (1037, 2019, 127, 65535)]:
            node = subprocess.check_output(["node", str(script), *map(str, args)])
            self.assertEqual(run_scale(scale_recipe(*args)), load_json(node))
