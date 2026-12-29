"""Fixed-time arrivals, serial service and visible queueing. A diagnostic without ranking."""

from time import perf_counter_ns

from .audit import require_equal
from .bench import _expected_checks, _verify_transport, check_adapter
from .checks import preflight
from .environment import environment, peak_rss
from .jsonio import integer, shape
from .stats import distribution
from .timing import Delivery, PROFILES, _until, serve_once, verify_sample


def _schedule(count, interval_ms, deadline_ms, page_size, profile):
    if profile not in PROFILES:
        raise ValueError("unknown link profile")
    return dict(
        count=integer(count, "offered", 1, 10000),
        interval_ms=integer(interval_ms, "interval", 1, 10000),
        deadline_ms=integer(deadline_ms, "deadline", 1, 60000),
        page_size=integer(page_size, "page size", 2, 4999),
        profile=profile,
    )


def scheduled_run(
    wire, *, count=100, interval_ms=20, deadline_ms=100, page_size=500, profile="loopback"
):
    design = _schedule(count, interval_ms, deadline_ms, page_size, profile)
    report = dict(
        format="scheduled/1",
        environment=environment(),
        checks=preflight(wire),
        adapter=wire.name,
        artifacts=wire.artifacts,
        design=design,
        arrivals=[],
    )
    with Delivery(profile, page_size=page_size) as service:
        report["warmup"] = serve_once(service, wire, "fresh", capture=True)
        origin = perf_counter_ns()
        for index in range(count):
            due = index * interval_ms * 1_000_000
            _until(origin + due)
            started = perf_counter_ns() - origin
            sample = None
            if started - due < deadline_ms * 1_000_000:
                sample = serve_once(service, wire, "fresh")
            end = perf_counter_ns() - origin
            report["arrivals"].append(
                dict(scheduled_ns=due, started_ns=started, worker_free_ns=end, sample=sample)
            )
    report["peak_process_rss_bytes"] = peak_rss()
    report["summary"] = _summary(report)
    return report


def _summary(report):
    require_equal(report["format"], "scheduled/1")
    require_equal(_expected_checks(), report["checks"])
    check_adapter(report["adapter"], report["artifacts"])
    integer(report["peak_process_rss_bytes"], "process peak bytes", 1)
    plan = _schedule(**report["design"])
    verify_sample(report["warmup"], "fresh", 0, plan["page_size"])
    require_equal(plan["count"], len(report["arrivals"]))
    budget = plan["deadline_ms"] * 1_000_000
    waits, totals, service, extra = [], [], [], []
    free = late = dropped = 0
    for index, entry in enumerate(report["arrivals"]):
        shape(entry, "scheduled_ns started_ns sample worker_free_ns", "arrival")
        scheduled = index * plan["interval_ms"] * 1_000_000
        require_equal(scheduled, entry["scheduled_ns"])
        started = integer(entry["started_ns"], "worker start", max(free, scheduled))
        free = integer(entry["worker_free_ns"], "worker finish", started)
        delay = started - scheduled
        waits.append(delay)
        item = entry["sample"]
        if delay >= budget:
            require_equal(None, item)
            dropped += 1
            continue
        if item is None:
            raise ValueError("unexplained missing work")
        verify_sample(item, "fresh", 0, plan["page_size"])
        require_equal(report["warmup"]["bytes"], item["bytes"])
        elapsed = item["complete_ns"]
        if elapsed > free - started:
            raise ValueError("service extends beyond worker occupancy")
        service.append(elapsed)
        totals.append(delay + elapsed)
        extra.append(free - started - elapsed)
        late += int(totals[-1] > budget)
    observed = [report["warmup"]] + [
        r["sample"] for r in report["arrivals"] if r["sample"] is not None
    ]
    _verify_transport(
        {"service": observed},
        "fresh",
        dict(plan, link=PROFILES[plan["profile"]]),
        {"service": report},
    )
    requested = len(waits)
    return dict(
        attempted=requested,
        completed=len(totals),
        dropped=dropped,
        late=late,
        missed=late + dropped,
        completion_rate=len(totals) / requested,
        on_time_rate=(len(totals) - late) / requested,
        queue_ns=distribution(waits),
        service_ns=distribution(service) if service else None,
        scheduled_to_view_ns=distribution(totals) if totals else None,
        harness_ns=distribution(extra) if extra else None,
    )


def audit_schedule(report):
    actual = _summary(report)
    require_equal(actual, report["summary"])
    return actual
