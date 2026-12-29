"""Extension points for local consumers. Only reviewed code is executed by the caller."""

from hashlib import sha256
from pathlib import Path
import re

from .audit import digest, require_equal
from .checks import preflight
from .environment import environment
from .gate import grade
from .jsonio import integer, shape, load_json, encode
from .replay import expected_history
from .wire import Wire


def _identity(blob):
    return blob


def _id(value):
    if type(value) is not str or not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", value):
        raise ValueError("use a lowercase workload or adapter identifier")
    return value


class CustomWire(Wire):
    """The non-plugin command never imports executable code from a supplied data file."""

    def __init__(
        self, name, *, source, serialize, decode, compress=_identity, decompress=_identity
    ):
        self.name = "custom/" + _id(name)
        self.artifacts = {"adapter": sha256(Path(source).read_bytes()).hexdigest()}
        if not all(callable(fn) for fn in (serialize, decode, compress, decompress)):
            raise ValueError("expected adapter functions")
        self.serialize = serialize
        self.decode = decode
        self.compress = compress
        self.decompress = decompress


def grade_workload(workload, observed, *, reference=None):
    """Use an external, hand-reviewed chronological fixture without changing the core."""
    shape(workload, "version id input expected", "workload")
    integer(workload["version"], "version", 1, 1)
    name = _id(workload["id"])
    truth = workload["expected"]
    if (
        type(truth) is not list
        or not truth
        or not all(type(f) is dict and type(f.get("event")) is str and f["event"] for f in truth)
    ):
        raise ValueError("supply a nonempty array of named expected events")
    result = grade(truth, reference, side="baseline") if reference is not None else None
    if result is None or result["benchmark_allowed"]:
        result = grade(truth, observed)
    return dict(result, workload=name, fixture=digest(workload))


def cross_read(left, right):
    """Stronger than logical equivalence. Both peers claim to speak the same format."""
    observations = []

    def both(frame):
        a, b = (wire.pack(load_json(encode(frame))) for wire in (left, right))
        if a != b:
            raise ValueError(
                "different wire bytes, use compare for semantically equivalent formats"
            )
        require_equal(frame, left.restore(b), "$.left")
        decoded = right.restore(a)
        require_equal(frame, decoded, "$.right")
        observations.append(
            dict(
                kind=frame["kind"],
                generation=frame["owner"]["generation"],
                decoded=digest(frame),
                bytes=len(a),
                sha256=sha256(a).hexdigest(),
            )
        )
        return decoded

    checks = preflight(both)
    report = dict(
        format="interop/1",
        environment=environment(),
        checks=checks,
        codecs=[dict(name=w.name, artifacts=w.artifacts) for w in (left, right)],
        observations=observations,
    )
    report["summary"] = _interop_summary(report)
    return report


def _interop_summary(report):
    from .bench import check_adapter
    from .story import transcript

    require_equal("interop/1", report["format"])
    controls = expected_history()
    require_equal(
        dict(benchmark_allowed=True, checked=len(controls), history=digest(controls)),
        report["checks"],
    )
    frames = [r["frame"] for r in transcript() if r["frame"] is not None]
    frames.append(frames[5])  # the in-flight callback challenged again after revocation
    require_equal(2, len(report["codecs"]))
    for codec in report["codecs"]:
        check_adapter(codec["name"], codec["artifacts"])
    for expected, row in zip(frames, report["observations"], strict=True):
        require_equal(digest(expected), row["decoded"])
        require_equal(expected["kind"], row["kind"])
        require_equal(expected["owner"]["generation"], row["generation"])
        integer(row["bytes"], "bytes", 1)
        if not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
            raise ValueError("missing wire fingerprint")
    return dict(
        messages=len(frames),
        checkpoints=len(controls),
        sizes=[r["bytes"] for r in report["observations"]],
        both_directions=True,
    )


def audit_interop(report):
    actual = _interop_summary(report)
    require_equal(actual, report["summary"])
    return actual
