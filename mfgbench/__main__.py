"""Offline command line. stdout contains one JSON value, including on a failed check."""

import argparse
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

from . import __version__
from .adapters import cross_read, grade_workload
from .arrivals import scheduled_run
from .audit import InvalidComparison, require_equal
from .bench import compare_wires, calibrate
from .checks import check_suite, handoff, scale_check
from .components import run_components
from .documents import document_case
from .drawings import document_trial
from .environment import environment
from .evidence import audit, save, seal, verify_export
from .families import solve
from .gate import grade, fault_trial
from .jsonio import encode, load_json
from .ledger import ledger, sqlite_ledger
from .replay import CASES, expected_history, run_history
from .scale import scale_recipe
from .timing import EVENTS, PROFILES
from .wire import Wire


def parser():
    root = argparse.ArgumentParser(
        prog="mfgbench", description="Check manufacturing results before measuring delivery."
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    def command(name, help_text, *, adapter=False):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.add_argument("--output", type=Path, help="new JSON file for the complete result")
        if adapter:
            if name not in ("compare", "interop", "components"):
                sub.add_argument(
                    "--adapter",
                    default="json",
                    help="json, columns, arrow-json, arrow or serde with optional +gzip or +ccpack",
                )
            sub.add_argument(
                "--serializer-wheel", type=Path, help="trusted local portable serializer wheel"
            )
            sub.add_argument(
                "--native-site",
                type=Path,
                help="trusted native extension directory for serde-native",
            )
            sub.add_argument("--ccpack", type=Path, help="trusted local compression executable")
        return sub

    check = command("check", "Run reviewed answers and correctness gates.", adapter=True)
    check.add_argument(
        "--suite", choices=("all", "inventory-v1", "delivery", "manufacturing"), default="all"
    )
    check.add_argument(
        "--independent", action="store_true", help="also run the independent Node consumer"
    )
    replay = command(
        "replay", "Return an exact chronological history or a domain answer.", adapter=True
    )
    replay.add_argument("--case", default="stream")
    command("faults", "Run the deliberate corruption tests and return first discrepancies.")
    packet = command("handoff", "Export the fictional 500-row ERP packet into a new directory.")
    packet.add_argument("directory", type=Path)
    compare = command("grade", "Check an external history against every reviewed checkpoint.")
    compare.add_argument("candidate", type=Path)
    compare.add_argument("--reference", type=Path)
    compare.add_argument(
        "--fixture", type=Path, help="a separate reviewed event fixture for a custom workload"
    )
    interop = command(
        "interop", "Require identical bytes and cross-decode both directions.", adapter=True
    )
    interop.add_argument("--left", default="serde")
    interop.add_argument("--right", default="serde-native")
    scale = command("scale", "Stream factory-1 records, replay updates and verify fingerprints.")
    scale.add_argument("--rows", type=int, default=1_000_000)
    scale.add_argument("--events", type=int, default=100_000)
    scale.add_argument("--page-size", type=int, default=500)
    scale.add_argument("--seed", type=int, default=1)
    scale.add_argument(
        "--export", type=Path, help="write three NDJSON streams into a new directory"
    )
    scale.add_argument(
        "--independent", action="store_true", help="regenerate the streams in JavaScript"
    )
    verify = command("verify-scale", "Regenerate and verify a factory-1 export.")
    verify.add_argument("directory", type=Path)
    timing = command(
        "compare", "Compare equivalent deliveries with raw paired measurements.", adapter=True
    )
    timing.add_argument("--baseline", default="json")
    timing.add_argument("--candidate", default="json+gzip")
    timing.add_argument("--events", nargs="+", choices=EVENTS, default=EVENTS)
    timing.add_argument("--seed", type=int, default=17)
    timing.add_argument("--page-size", type=int, default=500)
    parts = command(
        "components", "Measure prepared mixed and high-variation records.", adapter=True
    )
    parts.add_argument("--rows", type=int, default=500)
    parts.add_argument("--seed", type=int, default=1)
    parts.add_argument("--pairs", type=int, default=40)
    parts.add_argument("--workload", choices=("mixed", "serial"), default="mixed")
    parts.add_argument("--baseline", default="json")
    parts.add_argument("--candidate", default="json+gzip")
    calibration = command("calibrate", "Check known latency penalties against unchanged controls.")
    calibration.add_argument("--trials", type=int, default=10)
    calibration.add_argument("--seed", type=int, default=719)
    for sub in (timing, calibration):
        sub.add_argument("--pairs", type=int, default=40)
        sub.add_argument("--warmup", type=int, default=3)
        sub.add_argument(
            "--profile",
            choices=tuple(PROFILES),
            default="loopback" if sub is timing else "branch-office",
        )
    docs = command("drawings", "Measure storage, revision recovery and selective reads.")
    docs.add_argument("--pages", type=int, default=32)
    docs.add_argument("--page-bytes", type=int, default=32768)
    docs.add_argument("--repetitions", type=int, default=12)
    load = command("load", "Count queued, late and dropped scheduled requests.", adapter=True)
    load.add_argument("--count", type=int, default=100)
    load.add_argument("--interval-ms", type=int, default=20)
    load.add_argument("--deadline-ms", type=int, default=100)
    load.add_argument("--page-size", type=int, default=500)
    load.add_argument("--profile", choices=tuple(PROFILES), default="loopback")
    verify = command("audit", "Recompute conclusions from a saved report.")
    verify.add_argument("report", type=Path)
    report = commands.add_parser("report", help="Build a self-contained interactive HTML report.")
    report.add_argument("file", type=Path)
    browser = command("browser", "Verify rendered decisions with a local Playwright and Chromium.")
    browser.add_argument("--pairs", type=int, default=0)
    browser.add_argument("--capture", type=Path, help="a new directory for screenshots")
    browser.add_argument("--evidence", nargs="+", type=Path, default=[])
    serve = commands.add_parser("serve", help="Run the live demonstration on loopback only.")
    serve.add_argument("--port", type=int, default=8765)
    for sub in (report, serve):
        sub.set_defaults(output=None)
        sub.add_argument("--evidence", nargs="+", type=Path, default=[])
    return root


def replay_case(name, wire):
    if name == "stream":
        observed = run_history(wire=wire)
        result = grade(expected_history(), observed)
        if not result["benchmark_allowed"]:
            raise InvalidComparison(result)
        return dict(case=name, adapter=wire.name, answer=observed)
    if wire.name != "json":
        raise ValueError("transport adapters apply to the stream case")
    if name == "documents":
        return dict(case=name, answer=document_case("plain"))
    if name == "stock-history-017":
        case = load_json((CASES / "stock-history-017.json").read_bytes())
        answer = ledger(**case["input"])
        require_equal(answer, sqlite_ledger(**case["input"]))
    else:
        cases = load_json((CASES / "families.json").read_bytes())
        case = next((c for c in cases if c["id"] == name), None)
        if not case:
            raise ValueError("unknown case")
        answer = solve(name, case["input"])
    require_equal(case["expected"], answer)
    return dict(case=name, answer=answer)


def execute(args):
    def wire(name):
        return Wire(
            name,
            serializer_wheel=args.serializer_wheel,
            ccpack=args.ccpack,
            native_site=args.native_site,
        )

    action = args.command
    if action == "browser":
        from .browser import browser_run

        return seal(browser_run(evidence=args.evidence, pairs=args.pairs, capture=args.capture))
    if action == "report":
        from .presentation import write_page

        return write_page(args.file, args.evidence)
    if action == "serve":
        from .presentation import local_server

        with local_server(args.port, args.evidence) as server:
            print(
                "Open http://" + server.authority + "/ in a local browser. Ctrl+C stops the demo.",
                file=sys.stderr,
                flush=True,
            )
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return dict(stopped=True)
    if action == "check":
        start = perf_counter_ns()
        if args.suite == "manufacturing" and args.independent:
            raise ValueError("independent reader checks require inventory-v1, delivery or all")
        if args.suite == "manufacturing" and args.adapter != "json":
            raise ValueError("manufacturing uses domain decisions, specify delivery for adapters")
        passed = check_suite(
            independent=args.independent, wire=wire(args.adapter), suite=args.suite
        )
        return dict(
            passed=passed,
            adapter=args.adapter,
            elapsed_ns=perf_counter_ns() - start,
            environment=environment(),
        )
    if action == "replay":
        return replay_case(args.case, wire(args.adapter))
    if action == "faults":
        blocked = fault_trial()
        return dict(blocked=len(blocked), defects=blocked)
    if action == "handoff":
        return handoff(args.directory)
    if action == "grade":
        if args.fixture:
            reference = load_json(args.reference.read_bytes()) if args.reference else None
            if args.reference and reference is None:
                raise ValueError("invalid reference")
            return grade_workload(
                load_json(args.fixture.read_bytes()),
                load_json(args.candidate.read_bytes()),
                reference=reference,
            )
        truth = expected_history()
        if args.reference:
            baseline = grade(truth, load_json(args.reference.read_bytes()), side="baseline")
            if not baseline["benchmark_allowed"]:
                return baseline
        return grade(truth, load_json(args.candidate.read_bytes()))
    if action == "interop":
        return seal(cross_read(wire(args.left), wire(args.right)))
    if action == "scale":
        recipe = scale_recipe(args.rows, args.events, args.page_size, args.seed)
        return seal(scale_check(recipe, independent=args.independent, directory=args.export))
    if action == "verify-scale":
        return verify_export(args.directory)
    if action == "compare":
        result = compare_wires(
            wire(args.baseline),
            wire(args.candidate),
            events=args.events,
            profile=args.profile,
            pairs=args.pairs,
            warmup=args.warmup,
            seed=args.seed,
            page_size=args.page_size,
        )
        return seal(result)
    if action == "components":
        return seal(
            run_components(
                wire(args.baseline),
                wire(args.candidate),
                workload=args.workload,
                rows=args.rows,
                seed=args.seed,
                pairs=args.pairs,
            )
        )
    if action == "calibrate":
        return seal(
            calibrate(
                profile=args.profile,
                pairs=args.pairs,
                warmup=args.warmup,
                seed=args.seed,
                trials=args.trials,
            )
        )
    if action == "drawings":
        return seal(
            document_trial(count=args.pages, size=args.page_bytes, repetitions=args.repetitions)
        )
    if action == "load":
        return seal(
            scheduled_run(
                wire(args.adapter),
                count=args.count,
                profile=args.profile,
                interval_ms=args.interval_ms,
                deadline_ms=args.deadline_ms,
                page_size=args.page_size,
            )
        )
    if action == "audit":
        return audit(load_json(args.report.read_bytes()))
    raise ValueError("unknown command")


def _emit(data):
    sys.stdout.buffer.write(encode(data) + b"\n")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.output and args.output.exists():
            raise ValueError("output exists, choose a fresh file")
        result = execute(args)
        invalid = result.get("benchmark_allowed") is False
        if args.output:
            save(args.output, result)
            if not invalid:
                result = dict(
                    saved=True,
                    format=result.get("format", args.command),
                    evidence_sha256=result.get("evidence_sha256"),
                )
        _emit(result)
        return int(invalid)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
        ImportError,
        EOFError,
        subprocess.SubprocessError,
    ) as error:
        detail = dict(benchmark_allowed=False)
        if isinstance(error, InvalidComparison):
            detail.update(error.detail)
        elif isinstance(error, OSError):
            detail["error"] = error.strerror or type(error).__name__
        else:
            detail["error"] = str(error)
        if (
            args.output
            and not args.output.exists()
            and args.command
            in (
                "compare",
                "components",
                "load",
                "calibrate",
                "interop",
                "check",
                "grade",
                "browser",
            )
        ):
            try:
                save(args.output, detail)
            except OSError:
                detail["output_error"] = "could not write the failure record"
        _emit(detail)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
