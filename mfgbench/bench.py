"""Paired deliveries, negative controls and offline evidence audits."""

from functools import lru_cache
import tracemalloc

from .audit import digest, require_equal
from .checks import preflight
from .environment import environment, peak_rss
from .jsonio import integer, shape, encode
from .replay import expected_history
from .stats import pair_plan, paired, distribution
from .timing import Delivery, EVENTS, PROFILES, STAGES, serve_once, verify_sample, oracle
from .view import identity, request
from .wire import Wire, split_name, verify_receipts

ARMS = ("baseline", "candidate")


@lru_cache(maxsize=1)
def _expected_checks():
    truth = expected_history()
    return dict(benchmark_allowed=True, checked=len(truth), history=digest(truth))


def _design(profile, events, pairs, warmup, seed, page_size=500):
    integer(page_size, "page size", 2, 4999)
    integer(pairs, "pairs", 1, 1000)
    integer(warmup, "warmup", 1, 20)
    integer(seed, "seed")
    if not events or len(events) != len(set(events)) or not set(events) <= set(EVENTS):
        raise ValueError("specify different, known deliveries")
    if profile not in PROFILES:
        raise ValueError("unknown link profile")
    return dict(
        profile=profile,
        link=PROFILES[profile].copy(),
        events=list(events),
        pairs=pairs,
        warmup=warmup,
        seed=seed,
        concurrency=1,
        page_size=page_size,
        primary="complete_ns",
        cache="warm sqlite, new reader, declared prior page",
        policy="paired-1",
    )


def _gate(wires):
    return {
        key: dict(adapter=w.name, artifacts=w.artifacts, checks=preflight(w, key))
        for key, w in wires.items()
    }


def _measure(link, wires, event, pairs, seed, penalty, *, capture=False):
    samples = []
    for i, order in enumerate(pair_plan(pairs, seed)):
        for key in order:
            hold = penalty if key == "candidate" else 0
            sample = serve_once(link, wires[key], event, penalty=hold, capture=capture and i == 0)
            samples.append(dict(pair=i + 1, arm=key, sample=sample))
    return samples


def _allocation(link, wire, event):
    # Probe a separate invocation so profiling cannot bias either timing arm.
    if tracemalloc.is_tracing():
        raise ValueError("run without an active allocation profiler")
    result = {}
    tracemalloc.start()
    try:

        def probe():
            result["peak"] = tracemalloc.get_traced_memory()[1]

        serve_once(link, wire, event, memory_probe=probe)
    finally:
        tracemalloc.stop()
    return result["peak"]


def _event(wires, event, design, seed, penalty, *, memory=True):
    with Delivery(design["profile"], page_size=design["page_size"]) as link:
        warm = _measure(link, wires, event, design["warmup"], seed + 1, 0, capture=True)
        samples = _measure(link, wires, event, design["pairs"], seed, penalty)
        allocations = {k: _allocation(link, w, event) for k, w in wires.items()} if memory else {}
        return dict(
            setup_ns=dict(seed=link.seed_ns, connection=link.connection_ns),
            warmup=warm,
            measured=samples,
            python_peak_bytes=allocations,
        )


def _check_plan(records, n, seed, event, penalty, page_size):
    require_equal(n * 2, len(records), "$.samples")
    by_side = {k: [] for k in ARMS}
    for i, order in enumerate(pair_plan(n, seed)):
        for j, arm in enumerate(order):
            row = records[2 * i + j]
            shape(row, "pair arm sample", "observation")
            require_equal(i + 1, row["pair"])
            require_equal(arm, row["arm"])
            sample = row["sample"]
            verify_sample(sample, event, penalty if arm == "candidate" else 0, page_size)
            by_side[arm].append(sample)
    return by_side


def _cost(samples):
    sizes = samples[0]["bytes"]
    for row in samples:
        require_equal(sizes, row["bytes"], "$.byte_count")
    return dict(
        bytes=sizes,
        process_cpu_ns=distribution([r["cpu_ns"] for r in samples]),
        stages_ns={k: distribution([r["ns"][k] for r in samples]) for k in STAGES},
    )


@lru_cache(maxsize=24)
def _expected_transport(event, width):
    expected, _ = oracle(event, width)
    owner = request(2, expected["page"], width)
    everything = [{k: v for k, v in r.items() if k != "decision"} for r in expected["rows"]]
    tag = digest([identity(owner), expected["revision"], 2 * width, everything])
    base = None
    if event in ("confirmed", "delta"):
        original, _ = oracle("fresh", width)
        initial = [{k: v for k, v in r.items() if k != "decision"} for r in original["rows"]]
        base = digest([identity(owner), 10, 2 * width, initial])
    sent = [] if event == "confirmed" else [everything[1]] if event == "delta" else everything
    # Reconstruct the complete response from the answer, independently of the sender.
    envelope = dict(
        owner=owner,
        revision=expected["revision"],
        total=2 * width,
        tag=tag,
        kind=expected["kind"],
        base=base,
        rows=sent,
    )
    return len(encode([owner, base])), len(encode(everything)), envelope


def _verify_transport(sides, event, plan, arms):
    request_size, logical, frame = _expected_transport(event, plan["page_size"])
    rate = plan["link"]["bytes_per_second"]
    delay = plan["link"]["one_way_ns"]
    for name, rows in sides.items():
        adapter = arms[name]["adapter"]
        verify_receipts(adapter, rows, frame)
        for sample in rows:
            sizes = sample["bytes"]
            require_equal(logical, sizes["logical"], "$.logical")
            require_equal(request_size, sizes["request"], "$.request")
            for stage, key in (("uplink", "request"), ("downlink", "payload")):
                lower = delay + ((sizes[key] + 4) * 10**9 // rate if rate else 0)
                if sample["ns"][stage] < lower:
                    raise ValueError(f"{stage} shorter than the declared link budget")


def _analyze(data, event, design, seed, arms_info, penalty=0, *, memory=True):
    shape(data, "setup_ns warmup measured python_peak_bytes", "event evidence")
    shape(data["setup_ns"], "seed connection", "setup")
    for ns in data["setup_ns"].values():
        integer(ns, "setup cost", 1)
    peaks = data["python_peak_bytes"]
    shape(peaks, "baseline candidate" if memory else "", "allocation probes")
    for value in peaks.values():
        integer(value, "allocation peak", 1)
    warm = _check_plan(data["warmup"], design["warmup"], seed + 1, event, 0, design["page_size"])
    sides = _check_plan(
        data["measured"], design["pairs"], seed, event, penalty, design["page_size"]
    )
    _verify_transport({arm: warm[arm] + sides[arm] for arm in ARMS}, event, design, arms_info)

    def contrast(field):
        return paired(*([r[field] for r in sides[k]] for k in ARMS))

    complete, first = contrast("complete_ns"), contrast("first_useful_ns")
    arms = {k: _cost(v) for k, v in sides.items()}
    a, b = [arms[k]["bytes"] for k in ARMS]
    for arm in ARMS:
        for sample in warm[arm]:
            require_equal(arms[arm]["bytes"], sample["bytes"], "$.warmup.bytes")
    for field in ("logical", "request"):
        require_equal(a[field], b[field], "$.work." + field)
    risks = []
    if complete["decision"] == "improvement":
        if first["decision"] == "regression":
            risks.append("first useful row")
        if design["pairs"] < 40:
            risks.append("insufficient tail samples")
        else:
            for label, metric in (("complete", complete), ("first", first)):
                if 10 * metric["candidate"]["p95"] > 11 * metric["baseline"]["p95"]:
                    risks.append(label + " p95")
        if 10 * b["framed"] > 11 * a["framed"]:
            risks.append("framed bytes")
        if memory and 10 * peaks["candidate"] > 11 * peaks["baseline"]:
            risks.append("Python allocations")
    decision = "tradeoff" if risks else complete["decision"]
    return dict(
        decision=decision,
        risks=risks,
        complete_ns=complete,
        first_useful_ns=first,
        arms=arms,
        framed_change_pct=100 * (b["framed"] / a["framed"] - 1),
    )


def check_adapter(name, artifacts):
    if not isinstance(name, str):
        raise ValueError("adapter identity missing")
    if name.startswith("custom/"):
        from .adapters import _id

        _id(name[7:])
        kind, coding, required = "custom", "", ["adapter"]
    else:
        kind, coding = split_name(name)
        required = []
    if kind in ("serde", "serde-native"):
        required.append("portable_wheel")
    if kind == "serde-native":
        required.append("native_extension")
    if coding == "ccpack":
        required.append("ccpack")
    shape(artifacts, " ".join(required), "artifacts")
    for code in artifacts.values():
        if type(code) is not str or len(code) != 64 or len(bytes.fromhex(code)) != 32:
            raise ValueError("invalid artifact identifier")


def check_arms(report):
    shape(report["arms"], "baseline candidate", "adapters")
    for arm in report["arms"].values():
        shape(arm, "checks adapter artifacts", "adapter")
        require_equal(_expected_checks(), arm["checks"], "$.checks")
        check_adapter(arm["adapter"], arm["artifacts"])
    integer(report["peak_process_rss_bytes"], "process peak bytes", 1)


def _check_header(report):
    design = report["design"]
    args = {k: design[k] for k in ("profile", "events", "pairs", "warmup", "seed", "page_size")}
    require_equal(_design(**args), design, "$.design")
    check_arms(report)
    return design


def _summary(report):
    require_equal("paired-delivery/1", report["format"])
    design = _check_header(report)
    shape(report["events"], " ".join(design["events"]), "event names")
    return {
        name: _analyze(report["events"][name], name, design, design["seed"] + 2 * i, report["arms"])
        for i, name in enumerate(design["events"])
    }


def compare_wires(
    baseline,
    candidate,
    *,
    profile="loopback",
    events=EVENTS,
    pairs=40,
    warmup=3,
    seed=17,
    page_size=500,
):
    design = _design(profile, events, pairs, warmup, seed, page_size)
    wires = dict(baseline=baseline, candidate=candidate)
    report = dict(
        format="paired-delivery/1",
        environment=environment(),
        design=design,
        arms=_gate(wires),
        events={},
    )
    for i, event in enumerate(events):
        report["events"][event] = _event(wires, event, design, seed + 2 * i, 0)
    report["peak_process_rss_bytes"] = peak_rss()
    report["summary"] = _summary(report)
    return report


def audit_comparison(report):
    actual = _summary(report)
    require_equal(actual, report["summary"], "$.summary")
    return actual


def _block_plan(trials, seed):
    for i, order in enumerate(pair_plan(trials, seed)):
        for j, arm in enumerate(order):
            yield dict(
                trial=i + 1, seed=seed + 4 * i + j * 2, penalty_pct=25 if arm == "candidate" else 0
            )


def _calibration_summary(report):
    require_equal("calibration/1", report["format"])
    design = _check_header(report)
    require_equal(["fresh"], design["events"])
    require_equal(500, design["page_size"])
    for arm in report["arms"].values():
        require_equal("json", arm["adapter"])
    trials = integer(report["trials"], "trials", 1, 50)
    require_equal(trials * 2, len(report["blocks"]))
    detected = false_wins = false_losses = 0
    outcomes = []
    for rule, block in zip(_block_plan(trials, design["seed"]), report["blocks"], strict=True):
        shape(block, "plan data", "block")
        require_equal(rule, block["plan"])
        info = _analyze(
            block["data"],
            "fresh",
            design,
            rule["seed"],
            report["arms"],
            rule["penalty_pct"],
            memory=False,
        )
        require_equal(info["arms"]["candidate"]["bytes"], info["arms"]["baseline"]["bytes"])
        result = info["complete_ns"]
        if rule["penalty_pct"]:
            detected += int(result["decision"] == "regression")
        else:
            false_wins += int(result["decision"] == "improvement")
            false_losses += int(result["decision"] == "regression")
        delivered = [
            sample["ns"]["release"] * 100 / (sample["complete_ns"] - sample["ns"]["release"])
            for row in block["data"]["measured"]
            if row["arm"] == "candidate"
            for sample in [row["sample"]]
        ]
        outcomes.append(dict(**rule, **result, release_pct=distribution(delivered)))
    standard = design == _design("branch-office", ["fresh"], 40, 3, 719)
    return dict(
        detected=detected,
        false_improvements=false_wins,
        false_regressions=false_losses,
        qualified=(trials == 10 and standard and detected >= 9 and false_wins == 0),
        outcomes=outcomes,
    )


def calibrate(*, trials=10, pairs=40, warmup=3, seed=719, profile="branch-office"):
    integer(trials, "trials", 1, 50)
    design = _design(profile, ["fresh"], pairs, warmup, seed)
    wires = {k: Wire("json") for k in ARMS}
    report = dict(
        format="calibration/1",
        environment=environment(),
        trials=trials,
        arms=_gate(wires),
        design=design,
        blocks=[],
    )
    for plan in _block_plan(trials, seed):
        data = _event(wires, "fresh", design, plan["seed"], plan["penalty_pct"], memory=False)
        report["blocks"].append(dict(plan=plan, data=data))
    report["peak_process_rss_bytes"] = peak_rss()
    report["summary"] = _calibration_summary(report)
    return report


def audit_calibration(report):
    actual = _calibration_summary(report)
    require_equal(actual, report["summary"], "$.summary")
    return actual
