from copy import deepcopy
import unittest

from mfgbench.bench import compare_wires, audit_comparison, calibrate, audit_calibration
from mfgbench.wire import Wire


class Evidence(unittest.TestCase):
    def test_audit_dropped_pairs_or_edited_series(self):
        report = compare_wires(
            Wire("json"), Wire("json+gzip"), events=["fresh", "confirmed"], pairs=2, warmup=1
        )
        self.assertEqual(audit_comparison(report), report["summary"])
        self.assertEqual(report["summary"]["fresh"]["decision"], "inconclusive")
        left = report["events"]["fresh"]["measured"]
        self.assertEqual(len(left), 4)
        for defect in ("dropped", "reverse", "sample", "summary", "warmup", "history", "event"):
            broken = deepcopy(report)
            r = broken["events"]["fresh"]
            if defect == "dropped":
                r["measured"].pop()
            if defect == "reverse":
                r["measured"].reverse()
            if defect == "sample":
                r["measured"][0]["sample"]["complete_ns"] = 5
            if defect == "summary":
                broken["summary"]["fresh"]["decision"] = "improvement"
            if defect == "warmup":
                r["warmup"].clear()
            if defect == "history":
                broken["arms"]["candidate"]["checks"]["history"] = "x"
            if defect == "event":
                broken["events"].pop("confirmed")
            with self.subTest(defect=defect), self.assertRaises(ValueError):
                audit_comparison(broken)

    def test_calibration_refuses_small_run_as_goal_proof(self):
        report = calibrate(trials=1, pairs=2, warmup=1, profile="loopback")
        self.assertFalse(audit_calibration(report)["qualified"])
        self.assertEqual(len(report["blocks"]), 2)
        report["blocks"].reverse()
        with self.assertRaises(ValueError):
            audit_calibration(report)

    def test_block_invalid(self):
        class Fault(Wire):
            def decode(self, data):
                decoded = super().decode(data)
                if decoded["kind"] == "delta":
                    decoded["rows"][0]["part"] = "0006"
                return decoded

        with self.assertRaises(ValueError):
            compare_wires(Wire("json"), Fault("json"), pairs=1, warmup=1)

    def test_late_corruption_invalidates_every_pair(self):
        class LateFault(Wire):
            count = 0

            def decode(self, data):
                result = super().decode(data)
                self.count += 1
                if self.count == 11:
                    # Eight deliveries in the preflight, one warm-up, one valid timed pair.
                    result["rows"][1].pop("on_hand")
                return result

        later = LateFault("json")
        with self.assertRaisesRegex(ValueError, "content tag"):
            compare_wires(Wire("json"), later, pairs=2, warmup=1, events=["fresh"])
        self.assertEqual(later.count, 11)
