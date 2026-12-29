import gzip
import unittest
from copy import deepcopy

from mfgbench.bench import compare_wires, audit_comparison
from mfgbench.adapters import CustomWire, cross_read, audit_interop, grade_workload
from mfgbench.wire import Wire
from mfgbench.jsonio import load_json, encode


class ExtensionTests(unittest.TestCase):
    def test_adapter_api(self):
        custom = CustomWire(
            "example1",
            source=__file__,
            serialize=encode,
            decode=load_json,
            compress=lambda data: gzip.compress(data, mtime=0),
            decompress=gzip.decompress,
        )
        result = compare_wires(Wire("json"), custom, events=["confirmed"], pairs=1, warmup=1)
        self.assertEqual(audit_comparison(result), result["summary"])
        result["arms"]["candidate"]["artifacts"].clear()
        with self.assertRaises(ValueError):
            audit_comparison(result)

    def test_codec_interop(self):
        report = cross_read(Wire("columns"), Wire("columns"))
        self.assertEqual(audit_interop(report)["messages"], 8)
        report["codecs"][0]["name"] = "serde-native"
        with self.assertRaises(ValueError):
            audit_interop(report)
        with self.assertRaises(ValueError):
            cross_read(Wire("json"), Wire("columns"))

    def test_external_answers(self):
        expected = [
            dict(event="issue", part="07", qty=None),
            dict(event="retry", part="07", qty=None),
        ]
        model = {"version": 1, "id": "transfer-9", "input": [[1, 1], [2, 1]], "expected": expected}
        observed = deepcopy(expected)
        self.assertTrue(grade_workload(model, observed)["benchmark_allowed"])
        observed[0].pop("qty")
        result = grade_workload(model, observed)
        self.assertFalse(result["benchmark_allowed"])
        self.assertEqual(result["event"], "issue")
        self.assertEqual(result["path"], "$[0].qty")
        with self.assertRaises(ValueError):
            grade_workload(dict(model, expected=[]), [])
