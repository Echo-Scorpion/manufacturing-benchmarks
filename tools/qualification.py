"""Run one explicitly selected local workload group serially. No uploads or installations."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def jobs(group, smoke):
    pairs = 2 if smoke else 40
    default = ["--pairs", str(pairs)]
    if group == "core":
        reduced = ["--rows", "800", "--events", "140"] if smoke else []
        yield "factory", ["scale", "--independent", *reduced]
        for profile in ("loopback", "branch-office"):
            for seed in (17, 41):
                suffix = [] if seed == 17 else ["--events", "fresh", "confirmed", "delta"]
                yield (
                    f"{profile}-{seed}",
                    ["compare", *default, "--profile", profile, "--seed", str(seed), *suffix],
                )
    elif group == "calibration":
        yield "controls", ["calibrate", *default, "--trials", "1" if smoke else "10"]
    elif group == "profiles":
        yield "indexed", ["drawings", "--repetitions", "2" if smoke else "12"]
        for adapter in ("json", "json+gzip"):
            yield (
                "fixed-" + adapter,
                [
                    "load",
                    "--profile",
                    "branch-office",
                    "--adapter",
                    adapter,
                    "--count",
                    "8" if smoke else "100",
                    "--interval-ms",
                    "30",
                ],
            )
        for size in (5, 4096):
            yield (
                f"width-{size}",
                ["compare", *default, "--page-size", str(size), "--events", "fresh", "delta"],
            )
        yield (
            "columns",
            ["compare", *default, "--baseline", "json+gzip", "--candidate", "columns+gzip"],
        )
        for kind in ("mixed", "serial"):
            yield kind, ["components", *default, "--workload", kind, "--candidate", "columns+gzip"]
    elif group == "interop":
        yield "native-cross", ["interop"]
        for adapter in ("serde-native", "serde-native+gzip", "json+ccpack", "serde-native+ccpack"):
            yield (
                adapter,
                [
                    "compare",
                    *default,
                    "--candidate",
                    adapter,
                    "--events",
                    "fresh",
                    "confirmed",
                    "delta",
                ],
            )
        yield (
            "serial-native",
            ["components", *default, "--workload", "serial", "--candidate", "serde-native"],
        )
    else:
        raise ValueError("unknown qualification group")


def execute(args):
    sys.path.insert(0, str(ROOT))
    from mfgbench.environment import source_id, environment
    from mfgbench.evidence import audit, save
    from mfgbench.jsonio import load_json

    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    source = source_id()
    config = dict(
        format="qualification/1",
        environment=environment(),
        group=args.group,
        smoke=args.smoke,
        runs=[],
    )
    optional = []
    if args.group == "interop":
        for key, value in (
            ("--serializer-wheel", args.serializer_wheel),
            ("--native-site", args.native_site),
            ("--ccpack", args.ccpack),
        ):
            if not value:
                raise ValueError("provide " + key + " for this group")
            optional.extend([key, str(value.resolve(strict=True))])
    for name, params in jobs(args.group, args.smoke):
        path = folder / (name + ".json")
        print("Running", name, flush=True)
        source_id.cache_clear()
        if source_id() != source:
            raise ValueError("running source changed")
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "mfgbench", *params, *optional, "--output", str(path)],
            cwd=ROOT,
            capture_output=True,
        )
        if proc.returncode:
            save(
                folder / "failed.json",
                dict(name=name, exit=proc.returncode, benchmark_allowed=False),
            )
            sys.stderr.buffer.write(proc.stderr)
            sys.stderr.buffer.write(proc.stdout)
            raise SystemExit(proc.returncode)
        raw = path.read_bytes()
        data = load_json(raw)
        if data["environment"]["source"] != source:
            raise ValueError("child used a different source")
        result = audit(data)
        config["runs"].append(
            dict(
                file=path.name,
                arguments=params,
                bytes=len(raw),
                sha256=sha256(raw).hexdigest(),
                format=result["format"],
            )
        )
        if args.group == "calibration" and not args.smoke and not result["summary"]["qualified"]:
            save(folder / "failed.json", dict(name=name, reason="control targets missed"))
            raise SystemExit(
                "Calibration did not qualify. Keep the observations and diagnose them."
            )
        print("Verified", path.name, flush=True)
    save(folder / "index.json", config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("core", "profiles", "calibration", "interop"))
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    parser.add_argument(
        "--smoke", action="store_true", help="exercise commands without qualification"
    )
    for opt in ("--serializer-wheel", "--native-site", "--ccpack"):
        parser.add_argument(opt, type=Path)
    execute(parser.parse_args())
