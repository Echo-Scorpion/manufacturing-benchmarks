"""Prepared encoding diagnostics. These counters never rank a complete operation."""

from hashlib import sha256
from time import perf_counter_ns, process_time_ns
import tracemalloc

from .audit import digest, require_equal
from .bench import _gate, check_arms
from .environment import environment, peak_rss
from .jsonio import encode, integer, shape
from .scale import original, record
from .stats import distribution, pair_plan
from .view import message, request, render_row
from .wire import receipt, verify_receipts

STEPS = ("serialize", "compress", "decompress", "decode")


def prepared(count, seed, workload):
    if workload not in ("mixed", "serial"):
        raise ValueError("expected mixed or serial profile")
    integer(count, "rows", 1, 9999)
    integer(seed, "seed", 0, 65535)
    oracle, rows = [], []
    for i in range(count):
        item = record(i, seed, original(i, seed))
        if workload == "serial":
            suffix = sha256(f"serial/1:{seed}:{i}".encode()).hexdigest()[:32]
            item["label"] += " " + suffix
        oracle.append(item)
        rows.append({k: v for k, v in item.items() if k != "decision"})
    return message(request(1, size=count, stream="factory-1"), 10, count, rows), oracle


def _observe(wire, frame, truth, *, memory=False, capture=False):
    metrics = {}

    def operation(step, fn, value):
        if memory:
            tracemalloc.reset_peak()
            prior = tracemalloc.get_traced_memory()[0]
        cpu = process_time_ns()
        start = perf_counter_ns()
        result = fn(value)
        elapsed = perf_counter_ns() - start
        cpu = process_time_ns() - cpu
        if memory:
            metrics[step] = tracemalloc.get_traced_memory()[1] - prior
        else:
            metrics[step] = dict(wall_ns=elapsed, process_cpu_ns=cpu)
        return result

    raw = operation("serialize", wire.serialize, frame)
    payload = operation("compress", wire.compress, raw)
    clear = operation("decompress", wire.decompress, payload)
    result = operation("decode", wire.decode, clear)
    if raw != clear:
        raise ValueError("different bytes after decompression")
    require_equal(frame, result)
    visible = [render_row(r) for r in result["rows"]]
    require_equal(truth, visible)
    if memory:
        return metrics
    return dict(
        stages=metrics,
        proof=digest(visible),
        serialized=len(raw),
        payload=len(payload),
        receipt=receipt(wire.name, raw, payload, capture=capture),
    )


def run_components(baseline, candidate, *, workload="mixed", rows=500, seed=1, pairs=40):
    integer(pairs, "pairs", 1, 1000)
    arms = dict(baseline=baseline, candidate=candidate)
    report = dict(
        format="components/1",
        environment=environment(),
        arms=_gate(arms),
        design=dict(workload=workload, rows=rows, seed=seed, pairs=pairs, warmup=1),
        samples=[],
        allocations={},
    )
    start = perf_counter_ns()
    frame, truth = prepared(rows, seed, workload)
    report.update(preparation_ns=perf_counter_ns() - start, logical=len(encode(frame)))
    report["warmup"] = {k: _observe(w, frame, truth, capture=True) for k, w in arms.items()}
    for i, order in enumerate(pair_plan(pairs, seed)):
        for name in order:
            report["samples"].append(
                dict(pair=i + 1, arm=name, **_observe(arms[name], frame, truth))
            )
    if tracemalloc.is_tracing():
        raise ValueError("disable existing allocation profiler")
    for name, wire in arms.items():
        tracemalloc.start()
        try:
            report["allocations"][name] = _observe(wire, frame, truth, memory=True)
        finally:
            tracemalloc.stop()
    report["peak_process_rss_bytes"] = peak_rss()
    report["summary"] = _summary(report)
    return report


def _summary(report):
    plan = report["design"]
    require_equal("components/1", report["format"])
    check_arms(report)
    integer(report["preparation_ns"], "preparation", 1)
    require_equal(1, plan["warmup"])
    frame, truth = prepared(plan["rows"], plan["seed"], plan["workload"])
    require_equal(len(encode(frame)), report["logical"])
    proof = digest(truth)
    groups = {"baseline": [], "candidate": []}
    require_equal(2 * plan["pairs"], len(report["samples"]))
    for i, order in enumerate(pair_plan(plan["pairs"], plan["seed"])):
        for j, name in enumerate(order):
            row = report["samples"][2 * i + j]
            require_equal(i + 1, row["pair"])
            require_equal(name, row["arm"])
            groups[name].append(row)
    summary = {}
    for name, items in groups.items():
        adapter = report["arms"][name]["adapter"]
        warm = report["warmup"][name]
        stats = dict(serialized=warm["serialized"], payload=warm["payload"])
        verify_receipts(adapter, [warm, *items], frame)
        for item in [warm, *items]:
            require_equal(proof, item["proof"])
            for k in ("serialized", "payload"):
                require_equal(warm[k], integer(item[k], k, 1))
            shape(item["stages"], " ".join(STEPS), "component stages")
            for cost in item["stages"].values():
                for key in ("wall_ns", "process_cpu_ns"):
                    integer(cost[key], key)
        for step in STEPS:
            values = [row["stages"][step] for row in items]
            times = {k: distribution([x[k] for x in values]) for k in ("wall_ns", "process_cpu_ns")}
            times["peak_allocated_bytes"] = integer(report["allocations"][name][step], "allocation")
            if step in ("serialize", "decode"):
                median = times["wall_ns"]["median"]
                times["rows_per_second"] = round(plan["rows"] * 1e9 / median) if median else None
            stats[step] = times
        summary[name] = stats
    return summary


def audit_components(report):
    result = _summary(report)
    require_equal(result, report["summary"])
    return result
