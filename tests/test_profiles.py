import unittest
from copy import deepcopy
from mfgbench.drawings import document_trial, audit_documents
from mfgbench.arrivals import scheduled_run, audit_schedule
from mfgbench.wire import Wire


class OtherProfiles(unittest.TestCase):
    def test_arrival_requires_original_wire_proof(self):
        result = scheduled_run(Wire("json+gzip"), count=1, page_size=8)
        result["warmup"]["receipt"]["gzip_b64"] = None
        with self.assertRaises(ValueError):
            audit_schedule(result)

    def test_load_checks_declared_format_and_link(self):
        result = scheduled_run(Wire("json+gzip"), count=1, page_size=11)
        altered = deepcopy(result)
        altered["adapter"] = "json"
        with self.assertRaises(ValueError):
            audit_schedule(altered)
        result["design"]["profile"] = "branch-office"
        stages = result["warmup"]["ns"]
        stages["query"] += stages["downlink"]
        stages["downlink"] = 0
        with self.assertRaisesRegex(ValueError, "downlink|uplink"):
            audit_schedule(result)

    def test_documents_preserve_page_order_and_cost(self):
        result = document_trial(count=8, size=1024, repetitions=2)
        summary = audit_documents(result)
        self.assertEqual(summary["page/plain"]["payload"], 9 * 1024)
        self.assertEqual(summary["whole/plain"]["payload"], 16 * 1024)
        self.assertLess(
            summary["page/plain"]["select_bytes"], summary["whole/plain"]["select_bytes"]
        )
        self.assertGreater(summary["page/gzip"]["dense_bytes"], 1024)
        altered = deepcopy(result)
        altered["samples"][0]["selected"] = "false"
        with self.assertRaises(ValueError):
            audit_documents(altered)

    def test_scheduled_work_includes_queue(self):
        sample = scheduled_run(
            Wire(), count=5, interval_ms=1, deadline_ms=1, page_size=10, profile="branch-office"
        )
        summary = audit_schedule(sample)
        self.assertGreater(summary["missed"], 0)
        self.assertEqual(summary["attempted"], 5)
        self.assertEqual(summary["dropped"] + summary["completed"], 5)
        self.assertTrue(summary["completed"] >= 1)
        sample["arrivals"][0]["scheduled_ns"] += 1
        with self.assertRaises(ValueError):
            audit_schedule(sample)
