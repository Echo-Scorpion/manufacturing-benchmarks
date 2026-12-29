"""Offline evidence checking. Recompute the result before accepting the headline."""

from hashlib import sha256
from pathlib import Path

from .audit import digest, require_equal
from .adapters import audit_interop
from .arrivals import audit_schedule
from .bench import audit_comparison, audit_calibration
from .browser import audit_browser
from .components import audit_components
from .drawings import audit_documents
from .jsonio import load_json, encode, integer
from .scale import run_scale


def save(path, data):
    """A new file or an explicit failure. Never replace a previous observation."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = encode(data) + b"\n"
    with path.open("xb") as file:
        file.write(raw)


def seal(report):
    if "evidence_sha256" in report:
        raise ValueError("duplicate evidence checksum")
    return dict(report, evidence_sha256=digest(report))


def verify_export(directory):
    folder = Path(directory)
    recipe = load_json((folder / "recipe.json").read_bytes())
    manifest = load_json((folder / "manifest.json").read_bytes())
    # The exported manifest and data could both be wrong. Regenerate independently of both.
    expected = run_scale(recipe)
    require_equal(expected, manifest, "$.manifest")
    for name, stream in expected["streams"].items():
        signature = sha256()
        size = lines = 0
        with (folder / (name + ".ndjson")).open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                size += len(chunk)
                lines += chunk.count(b"\n")
                signature.update(chunk)
        require_equal(
            stream, dict(bytes=size, count=lines, sha256=signature.hexdigest()), "$." + name
        )
    return dict(verified=True, proof=digest(expected), recipe=recipe)


def audit_scale(report):
    first = report["python"]
    require_equal(digest(first), report["proof"])
    if "node" in report:
        require_equal(first, report["node"], "$.node")
    require_equal(run_scale(first["recipe"]), first, "$.factory")
    return dict(recipe=first["recipe"], revision=first["revision"], independent="node" in report)


def audit(report):
    if not isinstance(report, dict):
        raise ValueError("expected an evidence object")
    data = report.copy()
    checksum = data.pop("evidence_sha256", None)
    require_equal(digest(data), checksum, "$.evidence_sha256")
    meta = data.get("environment")
    if type(meta) is not dict:
        raise ValueError("missing environment")
    for key in ("suite", "system", "release", "machine_class", "arch", "python", "sqlite", "zlib"):
        if type(meta.get(key)) is not str or not meta[key]:
            raise ValueError(f"missing {key}")
    for key in ("allowed_cpus", "logical_cpus", "timer_resolution_ns"):
        integer(meta.get(key), key, 1)
    code = meta.get("source")
    if type(code) is not str or len(code) != 64 or len(bytes.fromhex(code)) != 32:
        raise ValueError("missing runtime fingerprint")
    handlers = {
        "paired-delivery/1": audit_comparison,
        "calibration/1": audit_calibration,
        "scale-proof/1": audit_scale,
        "scheduled/1": audit_schedule,
        "drawings/1": audit_documents,
        "browser/1": audit_browser,
        "interop/1": audit_interop,
        "components/1": audit_components,
    }
    kind = data["format"]
    if kind not in handlers:
        raise ValueError("unknown report format")
    summary = handlers[kind](data)
    return dict(verified=True, format=kind, summary=summary, evidence_sha256=checksum)
