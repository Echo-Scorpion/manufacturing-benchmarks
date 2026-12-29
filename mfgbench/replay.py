"""Fictional ERP read, change, lost reply and recovery with separate expected states."""

from pathlib import Path
from tempfile import TemporaryDirectory

from .audit import require_equal
from .jsonio import encode, load_json
from .store import InventoryStore, project
from .view import Reader, message, request

CASES = Path(__file__).parent / "cases"


def recipe():
    return load_json((CASES / "stream.json").read_bytes())


def expected_page(page, size, count=1000, *, changed=False):
    """Independent v1 seed-one oracle. Only part 0002 changes in this trajectory."""
    rows = []
    amounts = (
        "-0.500000",
        "-0.375000",
        "-0.250000",
        "-0.125000",
        "0.000000",
        "0.125000",
        "0.250000",
        "0.375000",
        "0.500000",
    )
    for n in range(1 + (page - 1) * size, min(count, page * size) + 1):
        code = str(n).zfill(4)
        row = dict(
            part=code,
            label=("Guide", "Plate", "Rail, Ø", "Clip")[n % 4],
            job="J" + code,
            required=(n % 3) + 1,
        )
        if n == 2 and changed:
            row.update(on_hand="3.000000", decision="covered")
        elif n % 4 == 1:
            row.update(on_hand=amounts[n % 9], decision="short")
        elif n % 4 == 2:
            row.update(on_hand=None, decision="unknown")
        elif n % 4 == 3:
            row.update(decision="unknown")
        else:
            row.update(on_hand="0.000000", decision="short")
        rows.append(row)
    return rows


def expected_history():
    truth = recipe()
    return [
        dict(
            event=event,
            outcome=outcome,
            generation=generation,
            page=page,
            revision=revision,
            effects=effects,
            pending=pending,
            rows=expected_page(page, truth["size"], truth["count"], changed=revision == 11)
            if page
            else [],
        )
        for event, outcome, generation, page, revision, effects, pending in truth["checkpoints"]
    ]


def run_history(path=None, *, wire=None):
    """Use a new database. Drop the response after durable commit and retry after reopen."""
    if path is None:
        with TemporaryDirectory(prefix="handoff ") as temp:
            return run_history(Path(temp) / "history.sqlite", wire=wire)
    if Path(path).exists():
        raise ValueError("use a fresh database")
    settings = recipe()
    cmd = settings["command"]
    frames = []
    view = Reader()
    store = InventoryStore(path)

    def deliver(frame):
        return view.accept(wire(frame) if wire else load_json(encode(frame)))

    def load(gen, page=1, base=None):
        owner = request(gen, page, settings["size"])
        view.start(owner)
        rev, total, raw = store.query(page, settings["size"])
        return message(owner, rev, total, project(raw), base=base)

    def observe(event, outcome, pending=False):
        frames.append(
            dict(
                event=event,
                outcome=outcome,
                generation=view.generation,
                page=view.owner["page"] if view.owner else None,
                revision=view.current["revision"] if view.current else None,
                effects=store.effects(),
                pending=pending or view.pending,
                rows=view.visible(),
            )
        )

    try:
        store.seed(settings["count"], settings["seed"])
        first = load(1)
        observe("fresh", deliver(first))
        observe("confirmed", deliver(load(2, base=first)))
        observe("turn", deliver(load(3, page=2)))
        # Juggle A/B/A. The unreturned request for A predates both A's return and its change.
        late = load(4)
        back = load(5)
        observe("return", deliver(back))
        store.change(*cmd)
        observe("interrupted", "lost", pending=True)
        store.close()
        store = InventoryStore(path)
        require_equal(["recovered", 11], list(store.change(*cmd)), "$.receipt")
        observe("recovered", deliver(load(6, base=back)))
        observe("late", deliver(late))
        status, revision = store.change("stale-18", 10, "0006", "3.000000")
        require_equal(11, revision, "$.stale.revision")
        observe("stale", status)
        view = Reader()
        store.close()
        store = InventoryStore(path)
        observe("reopened", deliver(load(7)))
        view.revoke()
        observe("revoked", "denied" if deliver(late) == "suppressed" else "leaked")
    finally:
        store.close()
    return frames
