from contextlib import closing
import subprocess
from pathlib import Path
import unittest

from mfgbench.audit import require_equal
from mfgbench.checks import run_node
from mfgbench.jsonio import encode
from mfgbench.replay import expected_history, run_history
from mfgbench.story import Story, transcript
from tests import requires_node


class CrossConsumer(unittest.TestCase):
    @requires_node
    def test_retired_during_validation(self):
        script = Path(__file__).with_name("test_observer.mjs")
        subprocess.run(
            ["node", str(script)], input=encode(transcript()), check=True, capture_output=True
        )

    def test_captured_delivery(self):
        frames = []
        run_history(wire=lambda row: frames.append(row) or row)
        events = transcript()
        self.assertEqual(events[4]["status"], "lost")
        self.assertEqual(events[7]["status"], "stale")
        require_equal(frames[:-1], [d["frame"] for d in events if d["frame"]])
        with closing(Story()) as story:
            with self.assertRaises(ValueError):
                story.advance(2)
            for i, data in enumerate(events):
                require_equal(data, story.advance(i))
            with self.assertRaises(ValueError):
                story.advance(9)

    @requires_node
    def test_checked_rendering(self):
        frames = run_node("handoff.mjs", ["--stdin"], data=encode(transcript()))
        require_equal(expected_history(), frames)
        data = transcript()
        data[5]["frame"]["base"] = "different"
        with self.assertRaises(ValueError):
            run_node("handoff.mjs", ["--stdin"], data=encode(data))
