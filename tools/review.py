"""Read back two complete local qualifications. Never pool wall times across machines."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from .check_controls import answer
    from .package import build, ROOT
    from .qualification import jobs
else:
    from check_controls import answer
    from package import build, ROOT
    from qualification import jobs


def file_id(path):
    return sha256(path.read_bytes()).hexdigest()


def check_design(data, params):
    from mfgbench.__main__ import parser
    from mfgbench.audit import require_equal

    options = vars(parser().parse_args(params))
    action = options["command"]
    expected = dict(
        scale="scale-proof/1",
        compare="paired-delivery/1",
        components="components/1",
        calibrate="calibration/1",
        load="scheduled/1",
        interop="interop/1",
        drawings="drawings/1",
    )
    require_equal(expected[action], data["format"])
    if action == "scale":
        from mfgbench.scale import scale_recipe

        require_equal(scale_recipe(), data["python"]["recipe"])
        require_equal(True, data.get("frozen"))
        require_equal(data["python"], data["node"])
    if action == "interop":
        require_equal([options["left"], options["right"]], [k["name"] for k in data["codecs"]])
    for arm in ("baseline", "candidate"):
        if arm in options:
            require_equal(options[arm], data["arms"][arm]["adapter"])
    if action == "load":
        require_equal(options["adapter"], data["adapter"])
    for key in data.get("design", {}):
        if key in options:
            value = list(options[key]) if isinstance(options[key], tuple) else options[key]
            require_equal(value, data["design"][key], "$.design." + key)
    if action == "calibrate":
        require_equal(True, data["summary"]["qualified"])


def verify_group(folder, group, source, host=None):
    from mfgbench.jsonio import load_json
    from mfgbench.audit import require_equal
    from mfgbench.evidence import audit

    if (folder / "failed.json").exists():
        raise ValueError("failure marker in " + group)
    index = load_json((folder / "index.json").read_bytes())
    require_equal("qualification/1", index["format"])
    require_equal(group, index["group"])
    require_equal(False, index["smoke"])
    require_equal(source, index["environment"]["source"])
    expected_jobs = list(jobs(group, False))
    require_equal(len(expected_jobs), len(index["runs"]))
    output = {}
    artifacts = {}
    for (name, params), entry in zip(expected_jobs, index["runs"], strict=True):
        require_equal(params, entry["arguments"])
        require_equal(name + ".json", entry["file"])
        raw = (folder / (name + ".json")).read_bytes()
        require_equal(entry["bytes"], len(raw))
        require_equal(entry["sha256"], sha256(raw).hexdigest())
        data = load_json(raw)
        require_equal(entry["format"], data["format"])
        for key in (
            "source",
            "system",
            "arch",
            "python",
            "machine_class",
            "allowed_cpus",
            "sqlite",
            "zlib",
        ):
            require_equal(
                index["environment"][key], data["environment"][key], "$.environment." + key
            )
            if host:
                require_equal(host[key], data["environment"][key], "$.host." + key)
        checked = audit(data)
        check_design(data, params)
        participants = data.get("codecs", list(data.get("arms", {}).values()))
        for adapter in participants:
            for kind, code in adapter["artifacts"].items():
                require_equal(artifacts.setdefault(kind, code), code, "$.artifacts." + kind)
        output[name] = checked["summary"]
    return output


def review_machine(folder, source, artifacts, expected):
    from mfgbench.audit import require_equal
    from mfgbench.jsonio import load_json

    ci = load_json((folder / "ci.json").read_bytes())
    require_equal("local-ci/1", ci["format"])
    first = ci["first"]
    require_equal(True, ci["full"])
    require_equal(True, first["independent"])
    require_equal(expected, first["passed"])
    require_equal(0, ci["tests"]["skipped"])
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    if loader.errors:
        raise ValueError("unable to enumerate the packaged tests")
    require_equal(suite.countTestCases(), ci["tests"]["count"], "$.tests.count")
    if ci["tests"]["count"] < 1 or not 0 < first["extract_and_check_ns"] <= 900 * 10**9:
        raise ValueError("no tests or first-run budget missed")
    host = first["environment"]
    require_equal(source, host["source"])
    require_equal(dict(source=source, passed=True), ci["wheel"])
    for key, code in artifacts.items():
        require_equal(code, ci[key])
    require_equal(dict(benchmark_allowed=True, checked=10), ci["consumer"])
    groups = {
        k: verify_group(folder / k, k, source, host) for k in ("core", "profiles", "calibration")
    }
    controls = groups["calibration"]["controls"]
    sensitivity = answer(folder / "calibration" / "controls.json")
    for key, count in sensitivity["actual"].items():
        require_equal(controls[key], count, "$.controls." + key)
    core = groups["core"]
    comparisons = {}
    for profile in ("loopback", "branch-office"):
        for event in ("fresh", "confirmed", "delta"):
            results = [core[f"{profile}-{s}"][event] for s in (17, 41)]
            comparisons[f"{profile}/{event}"] = [
                dict(
                    decision=r["decision"],
                    change_pct=r["complete_ns"]["change_pct"],
                    baseline_ns=r["complete_ns"]["baseline"]["median"],
                    candidate_ns=r["complete_ns"]["candidate"]["median"],
                )
                for r in results
            ]
    return dict(
        host=host,
        first_run_ns=first["extract_and_check_ns"],
        tests=ci["tests"]["count"],
        factory=core["factory"],
        controls={k: v for k, v in controls.items() if k != "outcomes"},
        sensitivity={k: v for k, v in sensitivity.items() if k != "trials"},
        repeats=comparisons,
    )


def main():
    sys.path.insert(0, str(ROOT))
    from mfgbench.audit import require_equal
    from mfgbench.checks import check_suite
    from mfgbench.environment import source_id
    from mfgbench.evidence import audit, save
    from mfgbench.jsonio import load_json, encode
    from mfgbench.wire import Wire

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--browser", required=True, type=Path)
    parser.add_argument("--interop", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    expected = check_suite(independent=True, wire=Wire())
    if expected["corruptions_blocked"] < 20:
        raise ValueError("insufficient deliberate corruptions")
    with TemporaryDirectory(prefix="release review ") as folder:
        source = source_id()
        zip_path, wheel = build(folder)
        artifacts = dict(archive_sha256=file_id(zip_path), wheel_sha256=file_id(wheel))
    machines = [
        review_machine(root, source, artifacts, expected) for root in (args.first, args.second)
    ]
    if len({m["host"]["machine_class"] for m in machines}) != 2:
        raise ValueError("two distinct machine classes are required")
    require_equal(machines[0]["factory"], machines[1]["factory"])
    live = load_json(args.browser.read_bytes())
    require_equal(source, live["environment"]["source"])
    require_equal("browser/1", live["format"])
    browser = audit(live)["summary"]
    if live["design"]["pairs"] < 40 or browser["painted"] < 1:
        raise ValueError("insufficient browser measurements")
    for series in browser["fresh"].values():
        if series.get("paint_ms", {}).get("count") != live["design"]["pairs"]:
            raise ValueError("missing first useful row paint in browser trials")
    optional = verify_group(args.interop, "interop", source) if args.interop else None
    result = dict(
        format="review/1",
        source=source,
        **artifacts,
        machines=machines,
        passed=expected,
        browser=browser,
        optional=list(optional) if optional else [],
    )
    save(args.out, result)
    sys.stdout.buffer.write(encode(dict(verified=True, source=source, artifacts=artifacts)) + b"\n")


if __name__ == "__main__":
    main()
