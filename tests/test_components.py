import unittest
from mfgbench.components import run_components, audit_components, prepared
from mfgbench.wire import Wire


class ComponentTest(unittest.TestCase):
    def test_missing_compressed_witness_blocks_throughput(self):
        result = run_components(Wire(), Wire("columns+gzip"), rows=5, pairs=1)
        result["warmup"]["candidate"]["receipt"]["gzip_b64"] = None
        with self.assertRaises(ValueError):
            audit_components(result)

    def test_hand_case(self):
        frame, rows = prepared(5, 1, "mixed")
        self.assertEqual(frame["rows"][0]["part"], "0000001")
        self.assertNotIn("decision", frame["rows"][0])
        self.assertEqual(rows[4]["decision"], "covered")
        self.assertNotIn("on_hand", rows[2])
        high, other = prepared(5, 1, "serial")
        self.assertNotEqual(frame["rows"][0]["label"], high["rows"][0]["label"])
        self.assertEqual([r["decision"] for r in rows], [r["decision"] for r in other])

    def test_no_user_visible_ranking(self):
        arms = Wire(), Wire("columns+gzip")
        result = run_components(*arms, rows=63, pairs=2, workload="serial")
        left = audit_components(result)
        self.assertNotIn("decision", left)
        self.assertIn("process_cpu_ns", left["baseline"]["serialize"])
        result["samples"][1]["proof"] = "false"
        with self.assertRaises(ValueError):
            audit_components(result)

    def test_compressed_arm_cannot_be_reported_as_plain(self):
        result = run_components(Wire(), Wire("json+gzip"), rows=100, pairs=2)
        result["arms"]["candidate"]["adapter"] = "json"
        with self.assertRaises(ValueError):
            audit_components(result)
