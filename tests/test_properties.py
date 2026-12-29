"""Small independently calculated properties that defeat plausible shared failures."""

from copy import deepcopy
from decimal import Decimal
import random
import unittest
from mfgbench.audit import require_equal
from mfgbench.inventory import evaluate
from mfgbench.store import InventoryStore
from mfgbench.view import Reader, request, message
from mfgbench.families import solve
from mfgbench.ledger import sqlite_queue, sqlite_bom
from mfgbench.replay import expected_page


class StateAndArithmetic(unittest.TestCase):
    def test_thresholds_and_old_snapshots(self):
        rng = random.Random(807)
        for trial in range(60):
            n, seed = rng.randint(1, 64), rng.randrange(9)
            part = rng.randint(1, n)
            required = 1 + (part - 1 + seed) % 3
            amount = Decimal(required) + Decimal(rng.choice((-1, 0, 1))).scaleb(-6)
            stale = trial % 7 == 0
            recipe = dict(
                version=1,
                count=n,
                seed=seed,
                page_size=rng.randint(1, 31),
                revision=7,
                patch=dict(part=f"{part:04d}", on_hand=f"{amount:.6f}", base=6 if stale else 7),
            )
            source = deepcopy(recipe)
            evidence = evaluate(recipe, evidence=True)
            original = evidence["snapshot"]
            answer = evidence["final_rows"]
            require_equal(source, recipe)
            self.assertEqual(
                [p for page in original["pages"] for p in page],
                [f"{i:04d}" for i in range(1, n + 1)],
            )
            self.assertEqual(original["final_revision"], 7 if stale else 8)
            for i, (before, after) in enumerate(zip(original["rows"], answer, strict=True), 1):
                if i != part or stale:
                    require_equal(before, after)
                else:
                    self.assertEqual(Decimal(after["on_hand"]), amount)
                    self.assertEqual(
                        evidence["final_decisions"][i - 1]["decision"],
                        "covered" if amount >= required else "short",
                    )
                self.assertIsNot(before, after)
            expected = sum(
                (Decimal(r["on_hand"]) for r in answer if r.get("on_hand") is not None), Decimal(0)
            )
            self.assertEqual(expected * 1_000_000, original["after"]["known_micro"])

    def test_retry_after_other_commits(self):
        store = InventoryStore()
        self.addCleanup(store.close)
        store.seed(12)
        revision = 10
        originals = {}
        quantities = {}
        rng = random.Random(917)
        for step in range(100):
            if step % 5 == 4:
                command, status = rng.choice(list(originals.items()))
                self.assertEqual(store.change(*command), ("recovered", status))
            else:
                base = revision - 1 if step % 7 == 3 else revision
                n = rng.randint(1, 12)
                qty = f"{rng.randint(-2, 4)}.000001"
                command = (str(step), base, f"{n:04d}", qty)
                response = store.change(*command)
                if base == revision:
                    revision += 1
                    originals[command] = revision
                    quantities[n] = qty
                    self.assertEqual(response, ("applied", revision))
                else:
                    self.assertEqual(response, ("stale", revision))
            actual, size, records = store.query(1, 12)
            self.assertEqual((actual, size, store.effects()), (revision, 12, revision - 10))
            for index, qty in quantities.items():
                self.assertEqual(records[index - 1][2:4], (1, qty))

    def test_same_revision_disagreement_keeps_confirmed_cache(self):
        owner = request(1, size=5)
        page = expected_page(1, 5, 5)
        for row in page:
            del row["decision"]
        frame = message(owner, 10, 5, page)
        v = Reader()
        v.start(owner)
        v.accept(frame)
        frame["rows"][0]["label"] = "overwritten"
        self.assertEqual(v.visible()[0]["label"], "Plate")
        owner = request(2, size=5)
        v.start(owner)
        with self.assertRaisesRegex(ValueError, "same revision"):
            v.accept(message(owner, 10, 5, page))
        self.assertFalse(v.visible())
        self.assertTrue(v.pending)

    def test_conservation_and_sql_on_many_queues(self):
        rng = random.Random(9001)
        for _ in range(60):
            available = {k: rng.randint(-10, 200) for k in "ABC"}
            held = {k: rng.randint(0, 20) for k in "ABC"}
            queue = [
                [f"J{i:03d}", rng.choice("AAAAAAAAAABC"), rng.randint(1, 9)] for i in range(31)
            ]
            task = dict(available=available, held=held, queue=queue)
            picks = solve("skewed-demand", task)
            require_equal(picks, sqlite_queue(**task))
            remaining = {k: max(available[k] - held[k], 0) for k in "ABC"}
            for (job, part, need), (assigned, taken, missing, left) in zip(
                queue, picks, strict=True
            ):
                self.assertEqual(job, assigned)
                self.assertEqual(taken + missing, need)
                self.assertEqual(left + taken, remaining[part])
                self.assertEqual(left * missing, 0)
                self.assertGreaterEqual(min(taken, missing, left), 0)
                remaining[part] = left

    def test_shared_bom_rolls_up_all_paths(self):
        task = dict(
            versions=[["kit", 0, {"a": 2, "b": 3}], ["a", 0, {"z": 5}], ["b", 0, {"z": 7}]],
            orders=[["01", 1, "kit", 2]],
        )
        result = [["01", {"kit": 0, "a": 0, "b": 0}, {"z": 62}]]
        require_equal(result, solve("bom-revisions", task))
        require_equal(result, sqlite_bom(**task))
