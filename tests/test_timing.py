from copy import deepcopy
import unittest

from mfgbench.stats import pair_plan, paired, distribution
from mfgbench.audit import InvalidComparison
from mfgbench.timing import Delivery, STAGES, serve_once, verify_sample
from mfgbench.wire import Wire


class Trials(unittest.TestCase):
    def test_variable_pages_and_generation(self):
        for size in (5, 1173):
            with Delivery("loopback", page_size=size) as delivery:
                cached = serve_once(delivery, Wire("json"), "fresh")
                generated = serve_once(delivery, Wire("json"), "generated")
                self.assertEqual(cached["proof"], generated["proof"])
                self.assertEqual(cached["bytes"], generated["bytes"])
                self.assertEqual(cached["ns"]["generation"], 0)
                self.assertGreater(generated["ns"]["generation"], 0)
                self.assertEqual(generated["rows"], size)
                verify_sample(generated, "generated", 0, size)
                with self.assertRaises(ValueError):
                    verify_sample(generated, "fresh", 0, size)
        with self.assertRaises(ValueError):
            Delivery("loopback", page_size=5000)

    def test_decision_rule_hand_controls(self):
        base = [200] * 40
        self.assertEqual(paired(base, [150] * 40)["decision"], "improvement")
        self.assertEqual(paired(base, [250] * 40)["decision"], "regression")
        self.assertEqual(paired([100] * 40, [110] * 40)["decision"], "regression")
        self.assertEqual(paired([100] * 40, [90] * 40)["decision"], "improvement")
        self.assertEqual(paired(base, base)["decision"], "inconclusive")
        self.assertEqual(paired(base, [145, 255] * 20)["decision"], "inconclusive")
        self.assertEqual(paired(base, [190] * 40)["decision"], "inconclusive")
        self.assertEqual(paired([100], [5])["decision"], "inconclusive")
        with self.assertRaises(ValueError):
            paired([1, 2], [1])
        with self.assertRaises(ValueError):
            paired([0], [1])
        self.assertEqual(distribution(list(range(1, 41)))["p95"], 38)
        self.assertNotIn("p95", distribution([100]))
        self.assertEqual([x[0] for x in pair_plan(40, 7)].count("candidate"), 20)
        self.assertEqual(list(pair_plan(40, 7)), list(pair_plan(40, 7)))

    def test_real_frames(self):
        with Delivery("loopback") as delivery:
            for event in ("fresh", "confirmed", "turn", "delta", "resync"):
                for name in ("json", "columns+gzip"):
                    with self.subTest(event=event, adapter=name):
                        sample = serve_once(delivery, Wire(name), event)
                        self.assertEqual(sample["rows"], 500)
                        self.assertEqual(set(sample["ns"]), set(STAGES))
                        self.assertEqual(sum(sample["ns"].values()), sample["complete_ns"])
                        self.assertLess(sample["first_useful_ns"], sample["complete_ns"])
                        self.assertGreater(sample["bytes"]["framed"], sample["bytes"]["payload"])
                        self.assertEqual(
                            sample["sent"], {"confirmed": 0, "delta": 1}.get(event, 500)
                        )
                        verify_sample(sample, event, 0)
                        for field in ["first_useful_ns", "complete_ns", "proof", "rows"]:
                            broken = deepcopy(sample)
                            broken[field] = 0
                            with self.assertRaises(ValueError):
                                verify_sample(broken, event, 0)

    def test_positive_injection_and_invalid_message(self):
        with Delivery("loopback") as delivery:
            record = serve_once(delivery, Wire("json"), "fresh", penalty=25)
            self.assertGreater(record["hold_ns"], 0)
            self.assertGreaterEqual(record["ns"]["release"], record["hold_ns"])
            verify_sample(record, "fresh", 25)
            with self.assertRaises(ValueError):
                verify_sample(record, "fresh", 0)

            class Broken(Wire):
                def decode(self, data):
                    result = super().decode(data)
                    result["rows"].pop()
                    return result

            with self.assertRaises((ValueError, InvalidComparison)):
                serve_once(delivery, Broken("json"), "fresh")
