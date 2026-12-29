import unittest
from mfgbench.audit import require_equal, InvalidComparison
from mfgbench.checks import preflight
from mfgbench.jsonio import encode, load_json
from mfgbench.view import request, message
from mfgbench.wire import Wire


class Codecs(unittest.TestCase):
    def test_in_place_loss_reports_location_and_blocks_the_reference(self):
        def wrong(frame):
            if frame["owner"]["generation"] == 3:
                frame["rows"][2]["on_hand"] = None
            return frame

        with self.assertRaises(InvalidComparison) as hit:
            preflight(wrong, "baseline")
        where = hit.exception.detail
        self.assertEqual(
            (where["side"], where["event"], where["page"], where["revision"]),
            ("baseline", "turn", 2, 10),
        )
        self.assertEqual(where["path"], "$.rows[2].on_hand")
        self.assertEqual(where["expected"], "<absent>")
        self.assertIsNone(where["actual"])

    def test_transport_profiles(self):
        reference = preflight()
        for profile in ("json", "json+gzip", "columns", "columns+gzip"):
            with self.subTest(profile=profile):
                self.assertEqual(preflight(Wire(profile)), reference)

    def test_unknown_or_unprovisioned(self):
        for name in (
            "",
            "json+unknown",
            "serde",
            "serde-native",
            "json+ccpack",
            "columns+gzip+gzip",
        ):
            with self.assertRaises(ValueError):
                Wire(name)

    def test_column_presence(self):
        frame = message(request(1), 10, 1, [dict(part="0001", label="Ø", job="J0001", required=3)])
        wire = Wire("columns")
        require_equal(frame, wire(frame))
        for flag, value in [(0, None), (False, "0.000000"), (1, None)]:
            packet = load_json(wire.serialize(frame))
            packet[1][4][0] = flag
            packet[1][5][0] = value
            with self.assertRaises(ValueError):
                wire.decode(encode(packet))
        packet = load_json(wire.serialize(frame))
        packet[1][0] = []
        with self.assertRaises(ValueError):
            wire.decode(encode(packet))

    def test_truncation_and_wrong_output_block_preflight(self):
        for name in ("json", "columns+gzip"):
            wire = Wire(name)
            with self.assertRaises((ValueError, EOFError, OSError)):
                if name == "json":
                    wire.restore(wire.pack(dict(text="Plate Ø"))[:-1])
                else:
                    wire.decompress(b"bad")

        def corrupt(frame):
            if frame["rows"]:
                frame["rows"][0]["label"] = "replaced"
            return frame

        with self.assertRaises((ValueError, InvalidComparison)):
            preflight(corrupt)
