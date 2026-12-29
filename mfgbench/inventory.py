"""Pure recipe-v1 decisions. Only the optional evidence view exposes working state."""

import re

from .jsonio import integer, shape

UNIT = 1_000_000
QUANTITY = re.compile(r"-?[0-9]+\.[0-9]{6}")
LABELS = ("Plate", "Rail, Ø", "Clip", "Guide")


def micro(amount):
    if type(amount) is not str or not QUANTITY.fullmatch(amount):
        raise ValueError("on_hand requires a six-place decimal string")
    value = int(amount.replace(".", ""))
    if value == 0 and amount.startswith("-"):
        raise ValueError("zero must be unsigned")
    return value


def decimal(value):
    whole, remainder = divmod(abs(value), UNIT)
    sign = "-" if value < 0 else ""
    return f"{sign}{whole}.{remainder:06d}"


def validate(recipe):
    shape(recipe, "version seed count page_size revision patch", "recipe")
    integer(recipe["version"], "version", 1, 1)
    integer(recipe["seed"], "seed", 0, 8)
    integer(recipe["count"], "count", 0, 9999)
    integer(recipe["page_size"], "page_size", 1)
    integer(recipe["revision"], "revision")
    patch = recipe["patch"]
    if patch is not None:
        shape(patch, "base part on_hand", "patch")
        integer(patch["base"], "patch.base")
        if type(patch["part"]) is not str:
            raise ValueError("patch.part requires a string")
        micro(patch["on_hand"])


def generate(seed, count):
    rows, jobs = [], []
    for i in range(count):
        part = f"{i + 1:04d}"
        kind = i % 4
        row = {"part": part, "label": LABELS[kind]}
        if kind == 0:
            row["on_hand"] = decimal(((seed + i) % 9 - 4) * 125_000)
        elif kind == 1:
            row["on_hand"] = None
        elif kind == 3:
            row["on_hand"] = "0.000000"
        rows.append(row)
        jobs.append({"job": f"J{part}", "part": part, "required": 1 + (seed + i) % 3})
    return rows, jobs


def paginate(rows, size):
    ids = [row["part"] for row in rows]
    return [ids[i : i + size] for i in range(0, len(ids), size)]


def apply(rows, revision, patch):
    """Copy records before returning the new state, including on stale/no-op paths."""
    working = [row.copy() for row in rows]
    if patch is None:
        return "snapshot", revision, working
    if revision != patch["base"]:
        return "stale", revision, working
    for row in working:
        if row["part"] == patch["part"]:
            row["on_hand"] = patch["on_hand"]
            return "applied", revision + 1, working
    raise ValueError(f"unknown applicable part {patch['part']!r}")


def decide(rows, jobs):
    totals = dict(known_micro=0, nulls=0, absent=0, covered=0, short=0, unknown=0)
    results = []
    for row, job in zip(rows, jobs, strict=True):
        if row["part"] != job["part"]:
            raise ValueError("misaligned part and job")
        decision = "unknown"
        if "on_hand" not in row:
            totals["absent"] += 1
        elif row["on_hand"] is None:
            totals["nulls"] += 1
        else:
            units = micro(row["on_hand"])
            totals["known_micro"] += units
            decision = "covered" if units >= UNIT * job["required"] else "short"
        totals[decision] += 1
        results.append({"job": job["job"], "part": row["part"], "decision": decision})
    return totals, results


def evaluate(recipe, *, evidence=False):
    validate(recipe)
    rows, jobs = generate(recipe["seed"], recipe["count"])
    before, original = decide(rows, jobs)
    status, revision, working = apply(rows, recipe["revision"], recipe["patch"])
    after, final = decide(working, jobs)
    result = dict(
        status=status,
        rows=rows,
        jobs=jobs,
        pages=paginate(rows, recipe["page_size"]),
        before=before,
        after=after,
        final_revision=revision,
    )
    if evidence:
        return dict(
            snapshot=result, initial_decisions=original, final_rows=working, final_decisions=final
        )
    return result
