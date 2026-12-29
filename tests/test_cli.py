import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from mfgbench.jsonio import load_json, encode


def cli(*args, code=0):
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "mfgbench", *map(str, args)],
        capture_output=True,
        env=dict(os.environ, PYTHONUTF8="1"),
    )
    if proc.returncode != code:
        raise AssertionError((proc.stdout[:200], proc.stderr[:400], proc.returncode))
    return load_json(proc.stdout)


class CommandLine(unittest.TestCase):
    def test_no_rank_on_bad_adapter(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "failure.json"
            result = cli("compare", "--candidate", "undefined", "--output", output, code=1)
            self.assertFalse(result["benchmark_allowed"])
            self.assertEqual(load_json(output.read_bytes()), result)
            self.assertNotIn("summary", result)

    def test_first_run_and_replay(self):
        result = cli("check", "--adapter", "columns+gzip")
        self.assertEqual(result["passed"]["v1"], 6)
        self.assertEqual(result["passed"]["transport_packets"], 8)
        self.assertTrue(result["passed"]["delivery"]["benchmark_allowed"])
        self.assertIn("stock-history-017", result["passed"]["families"])
        ledger = cli("replay", "--case", "stock-history-017")
        self.assertEqual(ledger["answer"]["balances"][-1], [9, 0, 5])
        self.assertEqual(
            cli("replay", "--case", "stream")["answer"][5]["rows"][1]["decision"], "covered"
        )

    def test_actual_handoff_rejects_same_final_page(self):
        with tempfile.TemporaryDirectory() as temp:
            handoff = Path(temp) / "message exchange"
            cli("handoff", handoff)
            path = handoff / "expected.json"
            self.assertTrue(cli("grade", path)["benchmark_allowed"])
            content = load_json(path.read_bytes())
            content[1]["rows"][2]["on_hand"] = None
            candidate = handoff / "other.json"
            candidate.write_bytes(encode(content))
            invalid = cli("grade", candidate, code=1)
            self.assertFalse(invalid["benchmark_allowed"])
            self.assertEqual(invalid["event"], "confirmed")
            self.assertEqual(invalid["path"], "$[1].rows[2].on_hand")
            self.assertEqual(
                cli("grade", path, "--reference", candidate, code=1)["side"], "baseline"
            )

    def test_transport_and_scale_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "evidence.json"
            cli("compare", "--events", "delta", "--pairs", 1, "--warmup", 1, "--output", report)
            self.assertTrue(cli("audit", report)["verified"])
            raw = load_json(report.read_bytes())
            raw["events"]["delta"]["measured"].pop()
            report.write_bytes(encode(raw))
            self.assertFalse(cli("audit", report, code=1)["benchmark_allowed"])
            before = report.read_bytes()
            cli("check", "--output", report, code=1)
            self.assertEqual(before, report.read_bytes())
            data = Path(temp) / "sample"
            cli("scale", "--rows", 12, "--events", 9, "--export", data)
            self.assertTrue(cli("verify-scale", data)["verified"])
            with (data / "events.ndjson").open("ab") as f:
                f.write(b"\n")
            self.assertFalse(cli("verify-scale", data, code=1)["benchmark_allowed"])
