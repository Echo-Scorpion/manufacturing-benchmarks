"""Factory-1 stream. Memory grows with the changed keys, not the initial population."""

from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path

from .inventory import decimal
from .jsonio import encode, integer, shape

ABSENT = object()
LINES = ("Plate", "Rail, Ø", "Clip", "Guide", "Équerre", "Cafe\u0301", "板")


def scale_recipe(rows=1_000_000, events=100_000, page_size=500, seed=1):
    return dict(
        version="factory-1",
        rows=integer(rows, "rows", 1, 9_999_999),
        events=integer(events, "events", 0, 1_000_000),
        page_size=integer(page_size, "page_size", 1, 8192),
        seed=integer(seed, "seed", 0, 65535),
    )


def original(i, seed):
    kind = i % 10
    if kind == 1:
        return None
    if kind == 2:
        return ABSENT
    if kind == 3:
        return 0
    return ((seed + 17 * i) % 97 - 21) * 125_000


def record(i, seed, qty):
    part = f"{i + 1:07d}"
    required = 1 + (seed + i) % 5
    row = dict(part=part, job="J" + part, label=LINES[i % len(LINES)], required=required)
    outcome = "unknown"
    if qty is None:
        row["on_hand"] = None
    elif qty is not ABSENT:
        row["on_hand"] = decimal(qty)
        outcome = "covered" if qty >= required * 1_000_000 else "short"
    row["decision"] = outcome
    return row


def write_stream(directory, key, records):
    signature = sha256()
    length = size = 0
    output = nullcontext(None) if directory is None else (directory / (key + ".ndjson")).open("xb")
    with output as dest:
        for value in records:
            line = encode(value) + b"\n"
            signature.update(line)
            size += len(line)
            length += 1
            if dest:
                dest.write(line)
    return dict(count=length, bytes=size, sha256=signature.hexdigest())


def snapshot(recipe, changed, summary):
    seed = recipe["seed"]
    summary.update(known_micro=0, covered=0, short=0, unknown=0, absent=0, nulls=0)
    for i in range(recipe["rows"]):
        qty = changed[i] if i in changed else original(i, seed)
        if qty is ABSENT:
            summary["absent"] += 1
        elif qty is None:
            summary["nulls"] += 1
        else:
            summary["known_micro"] += qty
        row = record(i, seed, qty)
        summary[row["decision"]] += 1
        yield [1 + i // recipe["page_size"], row]


def history(recipe, changed, report):
    seed, count = recipe["seed"], recipe["rows"]
    revision = 10
    receipt = None
    for t in range(1, recipe["events"] + 1):
        if t % 10 == 0:
            command, base, i, qty = receipt
            status = "recovered"
        else:
            command = t
            i = (
                (seed + 104729 * (t // 5)) % count
                if t % 5 == 0
                else (seed + 31 * t) % min(64, count)
            )
            qty = ((seed + 7 * t) % 25 - 6) * 250_001
            base = revision - int(t % 10 == 9)
            if base == revision:
                status = "applied"
                changed[i] = qty
                revision += 1
                receipt = (command, base, i, qty)
            else:
                status = "stale"
        after = record(i, seed, changed[i] if i in changed else original(i, seed))
        report["outcomes"][status] += 1
        report["revision"] = revision
        yield [command, base, after["part"], decimal(qty), status, revision, after]


def run_scale(recipe, *, directory=None):
    shape(recipe, "version rows events page_size seed", "factory recipe")
    if recipe != scale_recipe(*(recipe[k] for k in ("rows", "events", "page_size", "seed"))):
        raise ValueError("expected factory-1")
    result = dict(
        recipe=recipe,
        before={},
        after={},
        streams={},
        revision=10,
        outcomes=dict(applied=0, stale=0, recovered=0),
    )
    if directory is not None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=False)
        (directory / "recipe.json").write_bytes(encode(recipe) + b"\n")
    changed = {}
    for name, generator in (
        ("initial", snapshot(recipe, changed, result["before"])),
        ("events", history(recipe, changed, result)),
        ("final", snapshot(recipe, changed, result["after"])),
    ):
        result["streams"][name] = write_stream(directory, name, generator)
    if directory:
        (directory / "manifest.json").write_bytes(encode(result) + b"\n")
    return result
