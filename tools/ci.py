"""Local correctness gate. Runs serially on a clean checkout, without external services."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from zipfile import ZipFile

from package import DIST, ROOT, TESTS, build, manifest

PY = sys.executable


def run(*args, cwd=ROOT, capture=False):
    result = subprocess.run(
        list(args),
        cwd=cwd,
        stdout=subprocess.PIPE if capture else None,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"},
        check=True,
    )
    if capture:
        return json.loads(result.stdout)


def first_run(package, work, independent=True):
    """Start at receipt of the ZIP. Copy/extract/startup/check are all on the clock."""
    start = perf_counter_ns()
    dest = Path(work) / "clean room"
    with ZipFile(package) as z:
        if sorted(z.namelist()) != sorted(DIST + "/" + p for p in [*manifest(), "SHA256SUMS"]):
            raise ValueError("unexpected distribution contents")
        z.extractall(dest)
    root = dest / DIST
    for line in (root / "SHA256SUMS").read_text(encoding="utf8").splitlines():
        expected, rel = line.split("  ", 1)
        if sha256((root / rel).read_bytes()).hexdigest() != expected:
            raise ValueError("mismatched file " + rel)
    options = ["--independent"] if independent else []
    answer = run(PY, "-B", "-S", "-m", "mfgbench", "check", *options, cwd=root, capture=True)
    total = perf_counter_ns() - start
    if total > 900 * 10**9:
        raise ValueError("first clean run exceeded 15 minutes")
    return root, dict(extract_and_check_ns=total, independent=independent, **answer)


def validate_wheel(path, work, independent, expected):
    # Extract a pure-Python wheel under an empty, isolated module root. Do not use user site packages.
    site = Path(work) / "wheel environment"
    with ZipFile(path) as wheel:
        wheel.extractall(site)
    options = ["--independent"] if independent else []
    cmd = (
        "import sys,runpy; sys.path.insert(0,'.'); runpy.run_module('mfgbench',run_name='__main__')"
    )
    reply = run(PY, "-B", "-I", "-S", "-c", cmd, "check", *options, cwd=site, capture=True)
    if (
        reply["passed"] != expected["passed"]
        or reply["environment"]["source"] != expected["environment"]["source"]
    ):
        raise ValueError("wheel differs from extracted source")
    return dict(source=reply["environment"]["source"], passed=True)


def test_run(independent):
    """Require every allowlisted suite to be present, with no silent skips in the full gate."""
    paths = {p.stem.removeprefix("test_") for p in (ROOT / "tests").glob("test_*.py")}
    if paths != set(TESTS):
        raise ValueError("test selection and distribution differ")
    code = """
import json,os,sys,unittest
os.environ["MFGBENCH_TEST_PYTHON_ONLY"] = sys.argv[1]
suite = unittest.defaultTestLoader.discover('tests',top_level_dir='.')
result = unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps(dict(count=result.testsRun,skipped=len(result.skipped))))
sys.exit(0 if result.wasSuccessful() else 1)
"""
    proof = run(PY, "-B", "-c", code, "0" if independent else "1", capture=True)
    if proof["count"] < len(TESTS) or (independent and proof["skipped"]):
        raise ValueError("full test selection did not run")
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--python-only", action="store_true", help="reduced gate without the independent port"
    )
    parser.add_argument("--record", type=Path, help="new JSON path for the gate result")
    args = parser.parse_args()
    independent = not args.python_only
    if independent and not shutil.which("node"):
        raise SystemExit(
            "The full gate needs Node. Use --python-only for a reduced correctness run."
        )
    if args.record and args.record.exists():
        raise FileExistsError("the requested record already exists")
    run(PY, "-B", "verify.py")
    run(PY, "-B", "verify.py", "--run", PY, "-B", "app.py")
    if independent:
        run(PY, "-B", "verify.py", "--run", "node", "ports/inventory.mts")
    tests = test_run(independent)
    with TemporaryDirectory(prefix="manufacturing test ") as work:
        folder = Path(work)
        archive, wheel = build(folder / "release")
        root, proof = first_run(archive, folder, independent)
        installed = validate_wheel(wheel, folder, independent, proof)
        run(PY, "-B", "verify.py", "--run", PY, "-B", "app.py", cwd=root)
        result = dict(
            format="local-ci/1",
            full=independent,
            first=proof,
            wheel=installed,
            tests=tests,
            archive_sha256=sha256(archive.read_bytes()).hexdigest(),
            wheel_sha256=sha256(wheel.read_bytes()).hexdigest(),
        )
        if independent:
            handoff = folder / "foreign reader"
            run(PY, "-B", "-m", "mfgbench", "handoff", handoff, cwd=root, capture=True)
            data = run("node", "ports/handoff.mjs", handoff, cwd=root, capture=True)
            observed = folder / "observed.json"
            observed.write_text(json.dumps(data), encoding="utf8")
            result["consumer"] = run(
                PY, "-B", "-m", "mfgbench", "grade", observed, cwd=root, capture=True
            )
        if args.record:
            args.record.parent.mkdir(parents=True, exist_ok=True)
            with args.record.open("x", encoding="utf8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
                f.write("\n")
        print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
