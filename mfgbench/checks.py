"""Independent acceptance checks. Timing cannot override a mismatch."""

from pathlib import Path
import subprocess
from time import perf_counter_ns

from .audit import digest, require_equal, compare, InvalidComparison
from .arrow_data import integration
from .documents import document_case
from .environment import ROOT, environment, peak_rss
from .families import solve
from .gate import fault_trial, grade
from .inventory import evaluate
from .jsonio import load_json, encode
from .ledger import ledger, sqlite_ledger, sqlite_queue, sqlite_bom
from .replay import CASES, expected_history, run_history
from .scale import run_scale
from .story import transcript
from .view import Reader, request, message


def run_node(entry, args, *, data=None):
    code = subprocess.run(
        ["node", str(ROOT / "ports" / entry), *args], input=data, capture_output=True, check=False
    )
    if code.returncode:
        raise ValueError(f"independent port failed ({entry}, exit {code.returncode})")
    return load_json(code.stdout)


def scale_check(recipe, *, independent=False, directory=None):
    report = dict(format="scale-proof/1", environment=environment())
    start = perf_counter_ns()
    result = run_scale(recipe, directory=directory)
    report.update(
        python=result, python_ns=perf_counter_ns() - start, peak_python_rss_bytes=peak_rss()
    )
    frozen = load_json((CASES / "factory-1.json").read_bytes())
    if recipe == frozen["recipe"]:
        require_equal(frozen, result, "$.frozen")
        report["frozen"] = True
    if independent:
        report["node_version"] = subprocess.check_output(["node", "-v"], text=True).strip()
        args = [str(recipe[k]) for k in ("rows", "events", "page_size", "seed")]
        start = perf_counter_ns()
        second = run_node("scale.mjs", args)
        report.update(node=second, node_with_startup_ns=perf_counter_ns() - start)
        require_equal(result, second, "$.streams")
    report["proof"] = digest(result)
    return report


def twins():
    case = load_json((CASES / "twins.json").read_bytes())
    expected, snapshots, packets = case["expected"], [], []
    for i, patch in enumerate(case["patches"]):
        packet = dict(case["recipe"], patch=patch)
        report = evaluate(packet, evidence=True)
        snapshot = report["snapshot"]
        require_equal(expected["revision"], snapshot["final_revision"])
        require_equal(expected["after"], snapshot["after"])
        require_equal(expected["initial"], [r["decision"] for r in report["initial_decisions"]])
        jobs = [d["job"] for d in report["final_decisions"] if d["decision"] == "covered"]
        require_equal([expected["covered"][i]], jobs)
        require_equal(None, snapshot["rows"][1 + 4 * i]["on_hand"])
        require_equal(patch["on_hand"], report["final_rows"][1 + 4 * i]["on_hand"])
        snapshots.append(snapshot)
        packets.append(packet)
    require_equal(*snapshots)
    return packets


def _deliver_packet(recipe, wire):
    """Feed the exact initial and working pages to an external transport adapter."""
    evidence = evaluate(recipe, evidence=True)
    answer = evidence["snapshot"]
    width = recipe["page_size"]
    for records, decisions, rev in (
        (answer["rows"], evidence["initial_decisions"], recipe["revision"]),
        (evidence["final_rows"], evidence["final_decisions"], answer["final_revision"]),
    ):
        reader = Reader()
        joined = [
            dict(r, job=j["job"], required=j["required"])
            for r, j in zip(records, answer["jobs"], strict=True)
        ]
        expected = [dict(r, decision=d["decision"]) for r, d in zip(joined, decisions, strict=True)]
        observed = []
        for i in range(max(1, len(answer["pages"]))):
            owner = request(i + 1, i + 1, min(9999, width))
            reader.start(owner)
            frame = message(owner, rev, len(records), joined[i * width : (i + 1) * width])
            source = load_json(encode(frame))
            decoded = wire(source)
            require_equal(frame, decoded, "$.transport")
            require_equal("page", reader.accept(decoded))
            observed.extend(reader.visible())
        require_equal(expected, observed, "$.rendered")


def inventory_check(independent=False, wire=None):
    paths = sorted((ROOT / "examples").glob("*/input.json"))
    require_equal(6, len(paths), "$.golden.count")
    packets = []
    for path in paths:
        recipe = load_json(path.read_bytes())
        expected = load_json((ROOT / "expected" / (path.parent.name + ".json")).read_bytes())
        require_equal(expected, evaluate(recipe), "$." + path.parent.name)
        packets.append(recipe)
    packets += twins()
    result = dict(v1=len(paths), equal_totals_different_jobs=True)
    if wire is not None:
        for packet in packets:
            _deliver_packet(packet, wire)
        result["transport_packets"] = len(packets)
    if independent:
        for seed in range(9):
            for count in (0, 1, 3, 36, 101, 500):
                packets.append(
                    dict(version=1, seed=seed, count=count, page_size=7, revision=10, patch=None)
                )
        packets.extend(
            [
                dict(packets[6], revision=2**53 + 1, patch=dict(packets[6]["patch"], base=2**53)),
                dict(
                    packets[6],
                    revision=2**53,
                    patch=dict(packets[6]["patch"], base=2**53, on_hand="9007199254740993.000001"),
                ),
            ]
        )
        second = run_node("inventory.mts", ["--batch"], data=encode(packets))
        require_equal([evaluate(p, evidence=True) for p in packets], second, "$.node")
        result["independent_v1"] = len(packets)
    return result


def domain_check():
    cases = load_json((CASES / "families.json").read_bytes())
    for case in cases:
        require_equal(case["expected"], solve(case["id"], case["input"]), "$." + case["id"])
        other = {"bom-revisions": sqlite_bom, "skewed-demand": sqlite_queue}.get(case["id"])
        if other:
            require_equal(case["expected"], other(**case["input"]), "$.sql." + case["id"])
    late = load_json((CASES / "stock-history-017.json").read_bytes())
    for reader in (ledger, sqlite_ledger):
        require_equal(late["expected"], reader(**late["input"]), "$.stock-history-017")
    require_equal(document_case("plain"), document_case("gzip"))
    return [c["id"] for c in cases] + ["stock-history-017", "documents"]


def preflight(wire=None, side="candidate"):
    truth = expected_history()
    events = iter(
        ["fresh", "confirmed", "turn", "return", "recovered", "late", "reopened", "revoked"]
    )

    def guarded(frame):
        event = next(events)
        # Keep the witness separate even if a third-party encoder mutates its argument.
        recovered = wire(load_json(encode(frame)))
        issue = compare(frame, recovered)
        if issue:
            raise InvalidComparison(
                dict(
                    side=side,
                    event=event,
                    page=frame["owner"]["page"],
                    revision=frame["revision"],
                    stage="decode",
                    **issue,
                )
            )
        return recovered

    observed = run_history(wire=guarded if wire is not None else None)
    result = grade(truth, observed, side=side)
    if not result["benchmark_allowed"]:
        raise InvalidComparison(result)
    return dict(result, history=digest(observed))


def check_suite(*, independent=False, wire=None, suite="all"):
    if suite not in ("all", "inventory-v1", "delivery", "manufacturing"):
        raise ValueError("unknown suite")
    answers = {}
    if suite in ("all", "inventory-v1"):
        answers.update(inventory_check(independent, wire))
    if suite in ("all", "manufacturing"):
        answers["families"] = domain_check()
    if suite in ("all", "delivery"):
        answers["delivery"] = preflight(wire)
        answers["corruptions_blocked"] = len(fault_trial())
        if independent:
            packets = transcript()
            frames = run_node("handoff.mjs", ["--stdin"], data=encode(packets))
            require_equal(expected_history(), frames, "$.independent_history")
            answers["independent_checkpoints"] = len(frames)
            first = packets[0]["frame"]["rows"]
            other = run_node("arrow.mjs", [], data=encode(integration(first)))
            require_equal(first, other, "$.integration_json")
            answers["independent_arrow_json_rows"] = len(other)
    return answers


def handoff(directory):
    """Interchange packet with the actual request/response sequence and expected display."""
    directory = Path(directory)
    frames = []

    def capture(frame):
        observed = load_json(encode(frame))
        frames.append(observed)
        return observed

    evidence = preflight(capture)
    events = transcript()
    require_equal(frames[:-1], [r["frame"] for r in events if r["frame"] is not None])
    cursor = iter(range(7))
    traffic = [
        dict(
            status=r["status"],
            effects=r["effects"],
            frame_index=next(cursor) if r["frame"] else None,
        )
        for r in events
    ]
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "recipe.json").write_bytes((CASES / "stream.json").read_bytes())
    (directory / "wire.json").write_bytes(encode(frames) + b"\n")
    (directory / "arrow.json").write_bytes(encode(integration(frames[0]["rows"])) + b"\n")
    (directory / "events.json").write_bytes(encode(traffic) + b"\n")
    (directory / "expected.json").write_bytes(encode(expected_history()) + b"\n")
    return dict(evidence, frames=len(frames), wire=digest(frames))
