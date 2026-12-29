import base64
import csv
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import StringIO
from pathlib import Path
import tempfile
import tomllib
import unittest
from zipfile import ZipFile

from mfgbench import __version__
from tools.package import DIST, INFO, ROOT, build, manifest


class Distribution(unittest.TestCase):
    def test_source_and_wheel_license_and_metadata(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
        self.assertEqual(project["version"], __version__)
        self.assertEqual(project["license"], "Apache-2.0")
        self.assertEqual(project["license-files"], ["LICENSE", "NOTICE"])
        self.assertEqual(project["dependencies"], [])
        license_text = (ROOT / "LICENSE").read_bytes()
        notice = (ROOT / "NOTICE").read_bytes()
        # Canonical Apache-2.0 text, including the unfilled example in the appendix.
        self.assertEqual(
            sha256(license_text).hexdigest(),
            "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
        )
        self.assertIn(b"Manufacturing Benchmark Dataset", notice)
        self.assertIn(b"Copyright 2026 Echo-Scorpion", notice)
        with tempfile.TemporaryDirectory() as folder:
            source, wheel = build(folder)
            with ZipFile(source) as z, ZipFile(wheel) as w:
                for name, raw in (("LICENSE", license_text), ("NOTICE", notice)):
                    self.assertEqual(z.read(f"{DIST}/{name}"), raw)
                    self.assertEqual(w.read(f"{INFO}/licenses/{name}"), raw)
                headers = BytesParser(policy=policy.default).parsebytes(w.read(INFO + "/METADATA"))
                self.assertFalse(headers.defects)
                self.assertEqual(headers["Metadata-Version"], "2.4")
                self.assertEqual(headers["Name"], project["name"])
                self.assertEqual(headers["Version"], __version__)
                self.assertEqual(headers["Requires-Python"], project["requires-python"])
                self.assertEqual(headers["License-Expression"], "Apache-2.0")
                self.assertIsNone(headers["License"])
                self.assertEqual(headers.get_all("License-File"), ["LICENSE", "NOTICE"])
                self.assertEqual(headers["Author"], "Echo-Scorpion")
                self.assertIn(
                    "Repository, https://github.com/Echo-Scorpion/manufacturing-benchmarks",
                    headers.get_all("Project-URL"),
                )
                self.assertEqual(headers.get_payload(decode=True), z.read(f"{DIST}/README.md"))

    def test_offline_build_is_reproducible(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = (build(Path(t) / name) for name in ("first", "second"))
            self.assertEqual([f.read_bytes() for f in a], [f.read_bytes() for f in b])
            archive, wheel = a
            for published in (archive, wheel):
                with ZipFile(published) as z:
                    self.assertIsNone(z.testzip())
                    names = z.namelist()
                    self.assertEqual(len(names), len(set(names)))
                    self.assertFalse(
                        any(
                            part in {".git", ".agents", ".claude", ".scratch", "work", ".."}
                            for name in names
                            for part in Path(name).parts
                        )
                    )
                    self.assertFalse(any(Path(name).is_absolute() for name in names))
                    for name in names:
                        payload = z.read(name)
                        for bad in (
                            b"C:" + bytes([92]) + b"Users",
                            b"/" + b"Users" + b"/",
                            b"/" + b"home" + b"/",
                            b"C:" + b"/" + b"Users" + b"/",
                        ):
                            self.assertNotIn(bad, payload)
                    if published == wheel:
                        record = next(n for n in names if n.endswith(".dist-info/RECORD"))
                        rows = list(csv.reader(StringIO(z.read(record).decode())))
                        self.assertEqual(sorted(r[0] for r in rows), sorted(names))
                        for name, checksum, length in rows:
                            if name == record:
                                continue
                            digest = (
                                base64.urlsafe_b64encode(sha256(z.read(name)).digest())
                                .decode()
                                .rstrip("=")
                            )
                            self.assertEqual(checksum, "sha256=" + digest)
                            self.assertEqual(int(length), len(z.read(name)))
                    else:
                        source = {n.partition("/")[2] for n in names}
                        self.assertEqual(source, set(manifest()) | {"SHA256SUMS"})
                        self.assertIn("SPEC.md", source)
                        self.assertIn("ports/inventory.mts", source)
                        self.assertIn("tools/ci.py", source)
                        self.assertNotIn("AGENTS.md", source)
