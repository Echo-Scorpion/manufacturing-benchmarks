from copy import deepcopy
import importlib.util
import unittest
from mfgbench.audit import require_equal
from mfgbench.checks import preflight
from mfgbench.inventory import generate
from mfgbench.wire import Wire
from mfgbench.arrow_data import integration, from_integration


class ArrowData(unittest.TestCase):
    def test_hand_checked_buffers(self):
        parts, jobs = generate(1, 4)
        rows = [
            dict(p, **{"job": j["job"], "required": j["required"]}) for p, j in zip(parts, jobs)
        ]
        document = integration(rows)
        batch = document["batches"][0]["columns"]
        # Plate, Rail comma space O-slash, Clip, Guide. The O-slash takes two bytes.
        self.assertEqual(batch[1]["OFFSET"], [0, 5, 13, 17, 22])
        self.assertEqual(batch[4]["DATA"], [1, 1, 0, 1])
        self.assertEqual(batch[5]["VALIDITY"], [1, 0, 0, 1])
        self.assertEqual(batch[5]["OFFSET"], [0, 9, 9, 9, 17])
        require_equal(rows, from_integration(document))
        require_equal([], from_integration(integration([])))
        for i, key, k, n in [
            (5, "VALIDITY", 1, 1),
            (4, "DATA", 0, 0),
            (0, "VALIDITY", 0, 0),
            (1, "OFFSET", 2, 12),
            (3, "DATA", 0, True),
        ]:
            malformed = deepcopy(document)
            malformed["batches"][0]["columns"][i][key][k] = n
            with self.assertRaises(ValueError):
                from_integration(malformed)

    def test_profile(self):
        require_equal(preflight(), preflight(Wire("arrow-json")))
        if not importlib.util.find_spec("pyarrow"):
            with self.assertRaisesRegex(ValueError, "[Pp]y[Aa]rrow"):
                Wire("arrow")
        else:
            require_equal(preflight(), preflight(Wire("arrow")))
