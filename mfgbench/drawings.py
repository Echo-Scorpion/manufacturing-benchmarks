"""Whole-revision versus immutable-page storage. Keep metadata and selective cost visible."""

from hashlib import sha256
from time import perf_counter_ns

from .audit import require_equal
from .documents import Archive, document_case, render_pages, compress
from .environment import environment, peak_rss
from .jsonio import integer
from .stats import distribution

LAYOUTS = ("whole/plain", "page/plain", "whole/gzip", "page/gzip")


def _recipe(count, size, repetitions):
    integer(count, "pages", 4, 512)
    integer(size, "page bytes", 32, 1_048_576)
    if count * size > 16 * 1024 * 1024:
        raise ValueError("use at most 16 MiB per drawing")
    return dict(
        pages=count,
        page_bytes=size,
        selection=[count, 3, 1],
        repetitions=integer(repetitions, "repetitions", 1, 200),
    )


def _order(repetitions):
    # Latin rotation. Each layout occupies each ordinal once in four repetitions.
    for i in range(repetitions):
        for j in range(len(LAYOUTS)):
            yield i + 1, LAYOUTS[(i + j) % len(LAYOUTS)]


def _hash(data):
    return sha256(data).hexdigest()


def _trial(layout, repetition, recipe, versions):
    kind, codec = layout.split("/")
    size = recipe["page_bytes"]
    indexes = recipe["selection"]
    start = perf_counter_ns()
    doc = Archive("Drawing-004", "west", codec)
    for rev, pages in enumerate(versions, 1):
        doc.commit(rev, pages if kind == "page" else [b"".join(pages)])
    costs = doc.stored_bytes()
    built = perf_counter_ns()
    if kind == "page":
        selected = doc.fetch("west", 2, indexes)
    else:
        content = doc.fetch("west", 2)[0]
        selected = [content[(n - 1) * size : n * size] for n in indexes]
    accessed = perf_counter_ns()
    previous = b"".join(doc.fetch("west", 1))
    revised = b"".join(doc.fetch("west", 2))
    recovered = perf_counter_ns()
    if (
        previous != b"".join(versions[0])
        or revised != b"".join(versions[1])
        or selected != [versions[1][n - 1] for n in indexes]
    ):
        raise ValueError("incorrect drawing revision or selection")
    manifest = doc.manifest("west", 2)
    keys = {manifest[i - 1][0] for i in indexes} if kind == "page" else {manifest[0][0]}
    needed = sum(len(doc.objects[k]) for k in keys) + len(doc.metadata("west", 2))
    dense = len(compress(versions[0][1], codec))
    return dict(
        layout=layout,
        repetition=repetition,
        previous=_hash(previous),
        revised=_hash(revised),
        selected=_hash(b"".join(selected)),
        objects=len(doc.objects),
        payload=costs["payload"],
        metadata=costs["metadata"],
        stored=costs["payload"] + costs["metadata"],
        select_bytes=needed,
        dense_bytes=dense,
        prepare_ns=built - start,
        select_ns=accessed - built,
        recover_ns=recovered - accessed,
    )


def document_trial(*, count=32, size=32768, repetitions=12):
    plan = _recipe(count, size, repetitions)
    env = environment()
    require_equal(document_case("plain"), document_case("gzip"))
    start = perf_counter_ns()
    versions = render_pages(count, size)
    generation = perf_counter_ns() - start
    report = dict(
        format="drawings/1",
        environment=env,
        design=plan,
        generation_ns=generation,
        samples=[_trial(layout, n, plan, versions) for n, layout in _order(repetitions)],
        peak_process_rss_bytes=peak_rss(),
    )
    report["summary"] = _summary(report)
    return report


def _summary(report):
    require_equal(report["format"], "drawings/1")
    plan = report["design"]
    count, size, n = (plan[k] for k in ("pages", "page_bytes", "repetitions"))
    require_equal(_recipe(count, size, n), plan)
    old, new = render_pages(count, size)
    expected = dict(
        previous=_hash(b"".join(old)),
        revised=_hash(b"".join(new)),
        selected=_hash(b"".join(new[i - 1] for i in plan["selection"])),
    )
    require_equal(len(LAYOUTS) * n, len(report["samples"]))
    groups = {k: [] for k in LAYOUTS}
    fields = ("objects", "payload", "metadata", "stored", "select_bytes", "dense_bytes")
    for item, (index, layout) in zip(report["samples"], _order(n), strict=True):
        for key, value in dict(**expected, repetition=index, layout=layout).items():
            require_equal(value, item[key], "$." + key)
        for key in fields:
            integer(item[key], key, 1)
        require_equal(item["objects"], count + 1 if layout.startswith("page/") else 2)
        require_equal(item["payload"] + item["metadata"], item["stored"])
        if layout.endswith("/plain"):
            require_equal(
                (count + 1 if layout == "page/plain" else 2 * count) * size, item["payload"]
            )
            require_equal(size, item["dense_bytes"])
        if item["select_bytes"] > item["stored"]:
            raise ValueError("impossible selective byte count")
        groups[layout].append(item)
    output = {}
    for layout, rows in groups.items():
        stats = {key: rows[0][key] for key in fields}
        for r in rows[1:]:
            require_equal(stats, {k: r[k] for k in fields})
        for field in ("prepare_ns", "select_ns", "recover_ns"):
            stats[field] = distribution([integer(r[field], field) for r in rows])
        output[layout] = stats
    return output


def audit_documents(report):
    result = _summary(report)
    require_equal(result, report["summary"])
    return result
