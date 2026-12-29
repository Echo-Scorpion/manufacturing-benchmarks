import copy
import json
import subprocess
import unittest
from pathlib import Path

from mfgbench.inventory import evaluate
from mfgbench.jsonio import encode, load_json
from tests import requires_node

ROOT = Path(__file__).resolve().parents[1]
TWINS = load_json((ROOT / "mfgbench/cases/twins.json").read_bytes())


def twin_packets():
    return [dict(TWINS["recipe"], patch=p) for p in TWINS["patches"]]


class Conformance(unittest.TestCase):
    def test_two_truths_one_summary(self):
        answers = []
        for i, recipe in enumerate(twin_packets()):
            unchanged = copy.deepcopy(recipe)
            report = evaluate(recipe, evidence=True)
            answers.append(report["snapshot"])
            expected = TWINS["expected"]
            self.assertEqual(answers[-1]["after"], expected["after"])
            self.assertEqual(answers[-1]["final_revision"], expected["revision"])
            self.assertEqual(
                [d["decision"] for d in report["initial_decisions"]], expected["initial"]
            )
            self.assertEqual(
                [d["job"] for d in report["final_decisions"] if d["decision"] == "covered"],
                [expected["covered"][i]],
            )
            self.assertEqual(report["final_rows"][1 + 4 * i]["on_hand"], "3.000000")
            self.assertIsNone(answers[-1]["rows"][1 + 4 * i]["on_hand"])
            self.assertEqual(recipe, unchanged)
        self.assertEqual(*answers)

    def test_boundaries(self):
        packet = twin_packets()[0]
        two = evaluate(packet)
        three = evaluate(dict(packet, page_size=3))
        self.assertEqual(three.pop("pages"), [["0001", "0002", "0003"], ["0004", "0005", "0006"]])
        self.assertEqual(two.pop("pages"), [["0001", "0002"], ["0003", "0004"], ["0005", "0006"]])
        self.assertEqual(three, two)
        stale = evaluate(dict(packet, revision=11), evidence=True)
        self.assertEqual(stale["snapshot"]["status"], "stale")
        self.assertEqual(stale["snapshot"]["final_revision"], 11)
        self.assertEqual(stale["snapshot"]["before"], stale["snapshot"]["after"])
        self.assertEqual(stale["snapshot"]["rows"], stale["final_rows"])
        self.assertEqual(stale["initial_decisions"], stale["final_decisions"])

    def test_rejections(self):
        packet = twin_packets()[0]
        for patch in [
            dict(part="9999"),
            dict(base=False),
            *[
                dict(on_hand=q)
                for q in ("1.0", "1.0000000", "-0.000000", "1e6", "1.000000\\n", True, 0, None)
            ],
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                evaluate(dict(packet, patch=dict(packet["patch"], **patch)))
        for key, value in [
            ("count", 10000),
            ("seed", -1),
            ("revision", False),
            ("version", 2),
            ("page_size", 0),
            ("page_size", 1.0),
            ("count", True),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                evaluate(dict(packet, **{key: value}))
        for s in ('{"x":1,"x":2}', '{"x":1e900}', "NaN"):
            with self.assertRaises(ValueError):
                load_json(s)

    @requires_node
    def test_second_language(self):
        src = twin_packets()
        packets = [
            *src,
            dict(src[0], revision=2**53 + 1, patch=dict(src[0]["patch"], base=2**53)),
            dict(
                src[0],
                revision=2**53,
                patch=dict(src[0]["patch"], base=2**53, on_hand="9007199254740993.000001"),
            ),
        ]
        for seed in range(9):
            for count in (0, 1, 3, 36, 101, 500):
                packets.append(dict(TWINS["recipe"], seed=seed, count=count, page_size=7))
        proc = subprocess.run(
            ["node", "ports/inventory.mts", "--batch"],
            input=encode(packets),
            cwd=ROOT,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), [evaluate(p, evidence=True) for p in packets])
