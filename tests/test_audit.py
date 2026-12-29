from copy import deepcopy
from base64 import b64decode, b64encode
from hashlib import sha256
import unittest
from mfgbench.bench import compare_wires, audit_comparison
from mfgbench.evidence import audit, seal
from mfgbench.timing import PROFILES
from mfgbench.wire import Wire


class FalseClaims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = compare_wires(
            Wire(), Wire("json+gzip"), pairs=2, warmup=1, page_size=7, events=["fresh", "delta"]
        )

    def test_cannot_relabel_loopback_as_paced(self):
        changed = deepcopy(self.result)
        # Keep totals fixed, but guarantee an uplink below the claimed minimum.
        stages = changed["events"]["fresh"]["warmup"][0]["sample"]["ns"]
        stages["parse_request"] += stages["uplink"]
        stages["uplink"] = 0
        changed["design"].update(profile="branch-office", link=PROFILES["branch-office"])
        with self.assertRaises(ValueError):
            audit(seal(changed))

    def test_cannot_relabel_gzip_as_plain_or_change_logical_length(self):
        changed = deepcopy(self.result)
        changed["arms"]["candidate"]["adapter"] = "json"
        with self.assertRaises(ValueError):
            audit_comparison(changed)
        changed = deepcopy(self.result)
        for data in changed["events"].values():
            for row in data["warmup"] + data["measured"]:
                row["sample"]["bytes"]["logical"] += 1
        with self.assertRaises(ValueError):
            audit_comparison(changed)

    def test_cpu_clock_and_machine_identity_are_required(self):
        for key in ("python", "source", "timer_resolution_ns", "allowed_cpus"):
            change = deepcopy(self.result)
            del change["environment"][key]
            with self.assertRaises(ValueError):
                audit(seal(change))

    def test_cross_arm_order_cannot_be_forged(self):
        r = deepcopy(self.result)
        r["events"]["fresh"]["measured"][0]["arm"] = r["events"]["fresh"]["measured"][1]["arm"]
        with self.assertRaises(ValueError):
            audit(seal(r))

    def test_cannot_relabel_plain_as_gzip_even_after_resealing(self):
        changed = compare_wires(Wire(), Wire(), pairs=1, warmup=1, page_size=5, events=["fresh"])
        changed["arms"]["candidate"]["adapter"] = "json+gzip"
        with self.assertRaises(ValueError):
            audit(seal(changed))

    def test_verify_real_compressed_bytes_after_resealing(self):
        changed = deepcopy(self.result)
        data = changed["events"]["fresh"]
        receipts = [
            row["sample"]["receipt"]
            for row in data["warmup"] + data["measured"]
            if row["arm"] == "candidate"
        ]
        damaged = b64decode(receipts[0]["gzip_b64"])[:-1] + b"\x11"
        receipts[0]["gzip_b64"] = b64encode(damaged).decode()
        for receipt in receipts:
            receipt["payload_sha256"] = sha256(damaged).hexdigest()
        with self.assertRaisesRegex(ValueError, "gzip"):
            audit(seal(changed))

    def test_cannot_change_payload_in_one_pair_or_replace_its_label(self):
        for key in ("adapter", "payload_sha256", "serialized_sha256"):
            changed = deepcopy(self.result)
            receipt = changed["events"]["fresh"]["measured"][1]["sample"]["receipt"]
            receipt[key] = "0" * 64
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit(seal(changed))
