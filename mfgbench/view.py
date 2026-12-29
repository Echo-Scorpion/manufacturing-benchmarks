"""Page delivery and conditional updates. A caller owns each generation."""

from copy import deepcopy

from .audit import digest
from .inventory import micro, UNIT
from .jsonio import integer, shape


def request(generation, page=1, size=500, *, scope="west", stream="inventory", query="all"):
    integer(page, "page", 1, 9999)
    integer(size, "size", 1, 9999)
    integer(generation, "generation", 1)
    if any(type(x) is not str or not x for x in (scope, stream, query)):
        raise ValueError("missing selection identity")
    return dict(
        scope=scope, stream=stream, query=query, generation=generation, page=page, size=size
    )


def identity(owner):
    return tuple(owner[k] for k in ("scope", "stream", "query", "page", "size"))


def message(owner, revision, total, rows, *, base=None):
    """Use a tag tied to identity, revision, ordering and every original field."""
    tag = digest([identity(owner), revision, total, rows])
    frame = dict(
        owner=owner.copy(),
        revision=revision,
        total=total,
        tag=tag,
        kind="page",
        base=None,
        rows=rows,
    )
    if base is not None and identity(base["owner"]) == identity(owner):
        if base["tag"] == tag:
            frame.update(kind="confirmed", base=tag, rows=[])
        elif base["revision"] + 1 == revision and len(rows) == len(base["rows"]):
            changed = [r for r, b in zip(rows, base["rows"]) if r != b]
            if len(changed) == 1:
                frame.update(kind="delta", base=base["tag"], rows=changed)
    return frame


def validate_row(row, number):
    shape(row, "part label job required" + (" on_hand" if "on_hand" in row else ""), "row")
    part = f"{number:04d}"
    if row["part"] != part or row["job"] != "J" + part or type(row["label"]) is not str:
        raise ValueError("part ordering, job identity or label invalid")
    integer(row["required"], "required", 1)
    if row.get("on_hand") is not None:
        micro(row["on_hand"])


def render_row(row):
    qty = row.get("on_hand")
    state = (
        "unknown"
        if qty is None
        else ("covered" if micro(qty) >= row["required"] * UNIT else "short")
    )
    return dict(row, decision=state)


class Reader:
    """Retain confirmed pages privately. Only commit a fully validated active result."""

    def __init__(self):
        self.owner = None
        self.generation = 0
        self.current = None
        self.pending = False
        self.cache = {}
        self.watermarks = {}

    def start(self, owner):
        if request(**owner) != owner or owner["generation"] <= self.generation:
            raise ValueError("retired generation")
        if self.owner and self.owner["scope"] != owner["scope"]:
            self.cache.clear()
        self.generation = owner["generation"]
        self.owner, self.pending, self.current = owner.copy(), True, None

    def revoke(self):
        self.cache.clear()
        self.current, self.owner, self.pending = None, None, False

    def accept(self, frame):
        shape(frame, "owner revision total tag kind base rows", "envelope")
        if not self.pending or frame["owner"] != self.owner:
            return "suppressed"
        request(**frame["owner"])
        key = identity(self.owner)
        rev = integer(frame["revision"], "revision")
        total = integer(frame["total"], "total", 0, 9999)
        if rev < self.watermarks.get(key[:2], 0):
            return "suppressed"
        rows = frame["rows"]
        if type(rows) is not list:
            raise ValueError("expected rows")
        kind = frame["kind"]
        if kind == "page":
            if frame["base"] is not None:
                raise ValueError("unexpected base")
        elif kind in ("delta", "confirmed"):
            base = self.cache.get(key)
            if base is None or base["tag"] != frame["base"] or base["total"] != total:
                raise ValueError("missing baseline, request a full page")
            if kind == "confirmed":
                if rows or rev != base["revision"]:
                    raise ValueError("invalid confirmation")
                rows = base["rows"]
            else:
                if len(rows) != 1 or rev != base["revision"] + 1:
                    raise ValueError("revision gap, request a full page")
                change = rows[0]
                if type(change) is not dict or not any(
                    r["part"] == change.get("part") for r in base["rows"]
                ):
                    raise ValueError("delta outside requested page")
                rows = [change if r["part"] == change["part"] else r for r in base["rows"]]
        else:
            raise ValueError("unknown message kind")
        start = (self.owner["page"] - 1) * self.owner["size"]
        if len(rows) != max(0, min(total - start, self.owner["size"])):
            raise ValueError("incomplete page")
        for number, row in enumerate(rows, start + 1):
            if type(row) is not dict:
                raise ValueError("invalid row")
            validate_row(row, number)
        if digest([key, rev, total, rows]) != frame["tag"]:
            raise ValueError("content tag mismatch")
        old = self.cache.get(key)
        if old and old["revision"] == rev and old["tag"] != frame["tag"]:
            raise ValueError("same revision has different data")
        complete = dict(frame, rows=rows, kind="page", base=None)
        self.cache[key] = self.current = deepcopy(complete)
        self.watermarks[key[:2]] = rev
        self.pending = False
        return kind

    def visible(self):
        if not self.current:
            return []
        return [render_row(row) for row in self.current["rows"]]
