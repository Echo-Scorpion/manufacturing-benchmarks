import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mfgbench.evidence import save
from mfgbench.environment import source_id
from tools.review import check_design, verify_group
from tools.qualification import jobs
from tools.check_controls import self_test, verify_order


class ReviewBindings(unittest.TestCase):
    def test_independent_control_calculations(self):
        self_test()
        with self.assertRaisesRegex(ValueError, "order block"):
            verify_order([{"arm": k} for k in ("baseline", "candidate") * 2], 719)

    def test_wrong_arms_or_plan(self):
        _, params = list(jobs("core", False))[1]
        report = dict(
            format="paired-delivery/1",
            design=dict(pairs=40, seed=17, profile="loopback"),
            arms={"candidate": {"adapter": "json+gzip"}, "baseline": {"adapter": "json"}},
        )
        check_design(report, params)
        report["design"]["pairs"] = 2
        with self.assertRaises(ValueError):
            check_design(report, params)
        report["design"]["pairs"] = 40
        report["arms"]["candidate"]["adapter"] = "json"
        with self.assertRaises(ValueError):
            check_design(report, params)

    def test_incomplete_group_and_fake_frozen_scale(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            save(
                folder / "index.json",
                dict(
                    format="qualification/1",
                    group="core",
                    smoke=False,
                    environment={"source": source_id()},
                    runs=[],
                ),
            )
            with self.assertRaises(ValueError):
                verify_group(folder, "core", source_id())
        with self.assertRaises(ValueError):
            check_design(
                dict(format="scale-proof/1", frozen=True, python={"recipe": {"rows": 10}}),
                ["scale", "--independent"],
            )
