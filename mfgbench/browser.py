"""Drive the real local interface with an explicitly installed Playwright and Chromium."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

from .audit import require_equal
from .environment import environment
from .jsonio import encode, integer, load_json
from .replay import expected_history
from .stats import distribution, pair_plan
from .wire import CONTROLS


def _order(pairs):
    if not integer(pairs, "browser pairs", 0, 200):
        return []
    arm = {"baseline": "json", "candidate": "json+gzip"}
    return [[arm[k] for k in row] for row in pair_plan(pairs, 237)]


def browser_run(*, evidence=(), pairs=0, capture=None):
    from .presentation import local_server, write_page, WEB

    order = _order(pairs)
    if capture:
        capture = Path(capture).resolve()
        capture.mkdir(parents=True, exist_ok=False)
    env = environment()
    with TemporaryDirectory(prefix="replay check ") as temp, local_server(0, evidence) as server:
        path = Path(temp) / "offline report.html"
        write_page(path, evidence)
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.06}, daemon=True)
        worker.start()
        try:
            settings = dict(
                url="http://" + server.authority + "/",
                file=path.as_uri(),
                formats=list(CONTROLS),
                answers=expected_history(),
                pairs=order,
                capture=str(capture) if capture else None,
            )
            run = subprocess.run(
                ["node", str(WEB / "probe.cjs")], input=encode(settings), capture_output=True
            )
        finally:
            server.shutdown()
            worker.join()
    if run.returncode:
        message = run.stderr.decode("utf-8", errors="replace").splitlines()
        hint = next(
            (s for s in message if s.startswith("Error:")), (message or ["unknown error"])[0]
        )
        if "playwright" in hint.lower():
            hint = "provide a local Playwright installation and matching Chromium"
        raise ValueError("browser QA failed. " + hint[:250])
    report = dict(
        format="browser/1",
        environment=env,
        design=dict(pairs=pairs, seed=237, formats=list(CONTROLS)),
        **load_json(run.stdout),
    )
    report["summary"] = _summary(report)
    return report


def _validate(item, expected, proof, adapter):
    require_equal(expected["event"], item["event"])
    require_equal(adapter, item["adapter"])
    require_equal(proof, item["proof"])
    require_equal(len(expected["rows"]), item["rows"])
    if expected["event"] != "interrupted":
        integer(item["body_bytes"], "response bytes", 1)
        integer(item["logical_bytes"], "uncompressed bytes", 1)
        if "+" not in adapter:
            require_equal(item["logical_bytes"], item["body_bytes"])
        integer(item["server_ns"], "server cost", 0)
    times = ["complete_dom_ms", "second_frame_ms"]
    if item["rows"]:
        times.append("first_dom_ms")
        if item["first_dom_ms"] > item["complete_dom_ms"]:
            raise ValueError("impossible display order")
    if "paint_ms" in item:
        if not item["rows"]:
            raise ValueError("paint without a visible row")
        times.append("paint_ms")
    if any(type(item[k]) not in (int, float) or item[k] < 0 for k in times):
        raise ValueError("invalid display timing")
    if item["second_frame_ms"] < item["complete_dom_ms"]:
        raise ValueError("invalid frame timing")


def _summary(report):
    from .presentation import _expected_display

    plan = report["design"]
    order = _order(plan["pairs"])
    require_equal("browser/1", report["format"])
    require_equal(dict(pairs=len(order), seed=237, formats=list(CONTROLS)), plan)
    require_equal(
        ["phone", "touch", "keyboard", "filter", "revocation", "wrong-base", "retry", "table"],
        report["checks"],
    )
    expected, proofs = expected_history(), _expected_display()
    marks = report["records"]
    require_equal(len(expected) * len(CONTROLS), len(marks))
    for index, item in enumerate(marks):
        i = index % len(expected)
        _validate(item, expected[i], proofs[i], CONTROLS[index // len(expected)])
        require_equal(bool(item["rows"]), item["displayed"])
    require_equal(len(order) * 2, len(report["trials"]))
    by_adapter = {"json": [], "json+gzip": []}
    for i, sides in enumerate(order):
        for j, adapter in enumerate(sides):
            trial = report["trials"][i * 2 + j]
            require_equal(i + 1, trial["pair"])
            require_equal(adapter, trial["adapter"])
            _validate(trial["mark"], expected[0], proofs[0], adapter)
            by_adapter[adapter].append(trial["mark"])
    timings = {}
    for adapter, items in by_adapter.items():
        if not items:
            continue
        for item in items:
            for key in ("body_bytes", "logical_bytes"):
                require_equal(items[0][key], item[key])
        timings[adapter] = {
            k: distribution([row[k] for row in items])
            for k in (
                "first_dom_ms",
                "complete_dom_ms",
                "second_frame_ms",
                "body_bytes",
                "paint_ms",
            )
            if all(k in row for row in items)
        }
    if order:
        require_equal(
            by_adapter["json"][0]["logical_bytes"], by_adapter["json+gzip"][0]["logical_bytes"]
        )
    return dict(
        checkpoints=len(marks),
        visible_rows=sum(m["rows"] for m in marks),
        painted=sum("paint_ms" in m for m in marks),
        fresh=timings,
    )


def audit_browser(report):
    result = _summary(report)
    require_equal(result, report["summary"])
    return result
