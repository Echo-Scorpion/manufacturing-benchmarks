"""External v1 boundary and independent decisions, including two indistinguishable summaries."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class InventoryTests(unittest.TestCase):
    def test_presence_cli(self):
        case = "03-missing-field"
        process = subprocess.run(
            [sys.executable, "app.py", "examples/" + case], cwd=ROOT, capture_output=True
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertIsNone(result["rows"][1]["on_hand"])
        self.assertNotIn("on_hand", result["rows"][2])
        self.assertEqual(
            result["after"],
            dict(known_micro=-375000, nulls=1, absent=0, covered=0, short=2, unknown=1),
        )
