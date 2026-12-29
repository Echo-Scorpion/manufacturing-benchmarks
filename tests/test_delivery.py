import unittest

from mfgbench.store import InventoryStore, project
from mfgbench.view import Reader, message, request


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.store = InventoryStore()
        self.addCleanup(self.store.close)
        self.store.seed(6)
        self.reader = Reader()

    def page(self, owner, base=None):
        revision, total, data = self.store.query(owner["page"], owner["size"])
        return message(owner, revision, total, project(data), base=base)

    def test_scope_and_generation(self):
        view = self.reader
        a = request(1, size=6)
        old = self.page(a)
        view.start(a)
        view.start(request(2, size=6, scope="east"))
        self.assertEqual(view.accept(old), "suppressed")
        self.assertTrue(view.pending)
        self.assertEqual(view.visible(), [])
        view.start(request(3, size=6))
        self.assertEqual(view.accept(old), "suppressed")
        self.assertEqual(view.accept(self.page(view.owner)), "page")
        self.assertEqual(view.accept(old), "suppressed")
        view.revoke()
        self.assertFalse(view.cache)
        self.assertEqual(view.visible(), [])

    def test_bad_frame_followed_by_full_resync(self):
        v = self.reader
        v.start(request(1, size=6))
        frame = self.page(v.owner)
        self.assertEqual(v.accept(frame), "page")
        self.store.change("receive", 10, "0002", "3.000000")
        v.start(request(2, size=6))
        changed = self.page(v.owner, frame)
        for damaged in [
            dict(changed, revision=12),
            dict(changed, base="bad"),
            dict(changed, rows=[]),
            dict(changed, tag="wrong"),
        ]:
            with self.assertRaises(ValueError):
                v.accept(damaged)
            self.assertTrue(v.pending)
            self.assertEqual(v.visible(), [])
        v.accept(self.page(v.owner))
        self.assertEqual(v.visible()[1]["decision"], "covered")
        v.start(request(3, size=6))
        self.assertEqual(v.accept(dict(frame, owner=v.owner)), "suppressed")
        self.assertTrue(v.pending)

    def test_deduplicated_receipts_and_rollback(self):
        s = self.store
        cmd = ("A", 10, "0002", "3.000000")
        self.assertEqual(s.change(*cmd), ("applied", 11))
        with self.assertRaisesRegex(ValueError, "intent"):
            s.change("A", 10, "0006", "3.000000")
        with self.assertRaisesRegex(ValueError, "unknown"):
            s.change("B", 11, "9999", "3.000000")
        self.assertEqual(s.change("C", 11, "0003", "0.000000"), ("applied", 12))
        self.assertEqual(s.change(*cmd), ("recovered", 11))
        self.assertEqual(s.effects(), 2)
        self.assertEqual(s.query(1, 6)[0], 12)

    def test_mutations_block_timing(self):
        from mfgbench.gate import fault_trial

        result = fault_trial()
        self.assertGreaterEqual(len(result), 20)
        self.assertTrue(all(row["benchmark_allowed"] is False for row in result))
        self.assertEqual(len(set(x["name"] for x in result)), len(result))
