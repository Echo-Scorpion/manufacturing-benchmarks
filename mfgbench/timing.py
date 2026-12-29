"""Single outstanding request over a real loopback socket, with optional link pacing."""

from contextlib import ExitStack, closing
from functools import lru_cache
import socket
from time import perf_counter_ns, process_time_ns, sleep

from .audit import digest, require_equal
from .jsonio import encode, integer, load_json, shape
from .replay import expected_page
from .store import InventoryStore, project
from .view import Reader, message, render_row, request
from .wire import receipt

PROFILES = {
    "loopback": dict(one_way_ns=0, bytes_per_second=0),
    "branch-office": dict(one_way_ns=4_000_000, bytes_per_second=1_250_000),
}
EVENTS = ("fresh", "confirmed", "turn", "delta", "resync", "generated")
STAGES = (
    "request",
    "uplink",
    "parse_request",
    "generation",
    "query",
    "prepare",
    "protocol",
    "serialize",
    "compress",
    "downlink",
    "decompress",
    "decode",
    "reconstruct",
    "first_row",
    "display",
    "release",
)
SENT = {"confirmed": 0, "delta": 1}
SIZE = 500


def _until(deadline):
    while (remaining := deadline - perf_counter_ns()) > 0:
        sleep(remaining / 1e9)


def _receive(sock, n):
    result = bytearray()
    while len(result) < n:
        chunk = sock.recv(n - len(result))
        if not chunk:
            raise EOFError("interrupted transfer")
        result.extend(chunk)
    return result


class Link:
    """Explicit 4-byte network-order lengths. One connection, no overlapping stages."""

    def __init__(self, pool, profile):
        self.settings = PROFILES[profile]
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(15)
            self.client = pool.enter_context(
                socket.create_connection(listener.getsockname(), timeout=15)
            )
            self.server = pool.enter_context(listener.accept()[0])
        for sock in (self.client, self.server):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(15)

    def exchange(self, body, *, reply=False):
        sender, receiver = (self.server, self.client) if reply else (self.client, self.server)
        frame = len(body).to_bytes(4, "big") + body
        rate = self.settings["bytes_per_second"]
        budget = self.settings["one_way_ns"] + (len(frame) * 10**9 // rate if rate else 0)
        deadline = perf_counter_ns() + budget
        output = bytearray()
        for offset in range(0, len(frame), 8192):
            block = frame[offset : offset + 8192]
            sender.sendall(block)
            output.extend(_receive(receiver, len(block)))
        if len(output) - 4 != int.from_bytes(output[:4], "big"):
            raise ValueError("framing mismatch")
        if budget:
            _until(deadline)
        return bytes(output[4:])


class Delivery:
    """Hold the database and connections warm. Reset reader state for every arm."""

    def __init__(self, profile, *, page_size=SIZE):
        self.size = integer(page_size, "page size", 2, 4999)
        self.profile = profile
        self.pool = ExitStack()

    def __enter__(self):
        start = perf_counter_ns()
        try:
            self.original = self.pool.enter_context(closing(InventoryStore()))
            self.changed = self.pool.enter_context(closing(InventoryStore()))
            self.original.seed(2 * self.size)
            self.changed.seed(2 * self.size)
            self.changed.change("receive-17", 10, "0002", "3.000000")
            self.seed_ns = perf_counter_ns() - start
            start = perf_counter_ns()
            self.link = Link(self.pool, self.profile)
            self.connection_ns = perf_counter_ns() - start
            rev, total, records = self.original.query(1, self.size)
            self.base = message(request(1, size=self.size), rev, total, project(records))
            return self
        except BaseException:
            self.pool.close()
            raise

    def __exit__(self, *exc):
        self.pool.close()


def line(row, revision):
    if "on_hand" not in row:
        quantity = "absent"
    elif row["on_hand"] is None:
        quantity = "null"
    else:
        quantity = row["on_hand"]
    return " | ".join(
        (
            row["part"],
            row["label"],
            quantity,
            row["job"],
            str(row["required"]),
            row["decision"],
            "r" + str(revision),
        )
    )


@lru_cache(maxsize=len(EVENTS))
def oracle(event, size=SIZE):
    if event not in EVENTS:
        raise ValueError("unknown delivery")
    changed = event in ("delta", "resync")
    page = 2 if event == "turn" else 1
    rows = expected_page(page, size, count=2 * size, changed=changed)
    rev = 11 if changed else 10
    output = []
    for r in rows:
        quantity = r.get("on_hand", "absent")
        qty = "null" if quantity is None else quantity
        output.append(
            f"{r['part']} | {r['label']} | {qty} | {r['job']} | {r['required']} | {r['decision']} | r{rev}"
        )
    expected = dict(
        kind=event if event in SENT else "page",
        page=page,
        revision=rev,
        total=2 * size,
        rows=rows,
        display=output,
    )
    return expected, digest(expected)


def serve_once(delivery, wire, event, *, penalty=0, memory_probe=None, capture=False):
    """Measure through a complete text view. Compare every decoded decision off clock."""
    if event not in EVENTS or penalty not in (0, 25):
        raise ValueError("invalid trial")
    store = delivery.changed if event in ("delta", "resync") else delivery.original
    reader = Reader()
    if event in ("confirmed", "turn", "delta"):
        reader.start(delivery.base["owner"])
        reader.accept(delivery.base)
    previous = delivery.base if event in ("confirmed", "delta") else None
    page = 2 if event == "turn" else 1
    stamps = {}
    clock = perf_counter_ns
    cpu = process_time_ns()
    start = clock()
    owner = request(2, page, delivery.size)
    reader.start(owner)
    body = encode([owner, previous["tag"] if previous else None])
    stamps["request"] = clock()
    incoming = delivery.link.exchange(body)
    stamps["uplink"] = clock()
    params, tag = load_json(incoming)
    selection = request(**params)
    base = delivery.base if tag == delivery.base["tag"] else None
    stamps["parse_request"] = clock()
    if event == "generated":
        with closing(InventoryStore()) as new_store:
            new_store.seed(2 * delivery.size)
            stamps["generation"] = clock()
            revision, total, records = new_store.query(selection["page"], selection["size"])
    else:
        stamps["generation"] = stamps["parse_request"]
        revision, total, records = store.query(selection["page"], selection["size"])
    stamps["query"] = clock()
    projected = project(records)
    stamps["prepare"] = clock()
    frame = message(selection, revision, total, projected, base=base)
    stamps["protocol"] = clock()
    raw = wire.serialize(frame)
    stamps["serialize"] = clock()
    payload = wire.compress(raw)
    stamps["compress"] = clock()
    received = delivery.link.exchange(payload, reply=True)
    stamps["downlink"] = clock()
    clear = wire.decompress(received)
    stamps["decompress"] = clock()
    decoded = wire.decode(clear)
    stamps["decode"] = clock()
    kind = reader.accept(decoded)
    current = reader.current
    if not current:
        raise ValueError("response did not establish an active page")
    stamps["reconstruct"] = clock()
    first = line(render_row(current["rows"][0]), current["revision"])
    stamps["first_row"] = clock()
    rows = reader.visible()
    lines = [line(row, current["revision"]) for row in rows]
    stamps["display"] = clock()
    hold = (stamps["display"] - start) * penalty // 100
    if hold:
        _until(stamps["display"] + hold)
    stamps["release"] = clock()
    cpu = process_time_ns() - cpu
    if memory_probe:
        memory_probe()
    # No independent oracle work in the measured interval.
    expected, proof = oracle(event, delivery.size)
    observed = dict(
        kind=kind,
        page=current["owner"]["page"],
        revision=current["revision"],
        total=current["total"],
        rows=rows,
        display=lines,
    )
    require_equal(expected, observed, "$.delivery")
    require_equal(expected["display"][0], first, "$.first_useful")
    require_equal(frame, decoded, "$.frame")
    require_equal(len(frame["rows"]), SENT.get(event, delivery.size), "$.sent")
    if raw != clear or payload != received:
        raise ValueError("wire bytes changed")
    ns, prev = {}, start
    for k, timestamp in stamps.items():
        ns[k] = timestamp - prev
        prev = timestamp
    sizes = dict(
        logical=len(encode(projected)),
        request=len(body),
        serialized=len(raw),
        payload=len(payload),
        framed=len(body) + len(payload) + 8,
    )
    return dict(
        ns=ns,
        cpu_ns=cpu,
        complete_ns=prev - start,
        first_useful_ns=stamps["first_row"] - start,
        bytes=sizes,
        hold_ns=hold,
        rows=len(rows),
        sent=len(frame["rows"]),
        proof=proof,
        receipt=receipt(wire.name, raw, payload, capture=capture),
    )


def verify_sample(sample, event, penalty, size=SIZE):
    shape(
        sample,
        "ns cpu_ns complete_ns first_useful_ns bytes hold_ns rows sent proof receipt",
        "sample",
    )
    ns = sample["ns"]
    shape(ns, " ".join(STAGES), "timing stages")
    for value in ns.values():
        integer(value, "duration")
    integer(sample["cpu_ns"], "cpu duration")
    require_equal(event == "generated", ns["generation"] > 0)
    require_equal(SENT.get(event, size), sample["sent"])
    require_equal(size, sample["rows"])
    require_equal(oracle(event, size)[1], sample["proof"])
    total = sum(ns.values())
    require_equal(total, sample["complete_ns"])
    require_equal(total - ns["display"] - ns["release"], sample["first_useful_ns"])
    integer(sample["first_useful_ns"], "first useful", 1, total)
    require_equal((total - ns["release"]) * penalty // 100, sample["hold_ns"])
    if ns["release"] < sample["hold_ns"]:
        raise ValueError("latency injection missing")
    sizes = sample["bytes"]
    shape(sizes, "logical request serialized payload framed", "byte counts")
    for value in sizes.values():
        integer(value, "bytes", 1)
    require_equal(sizes["request"] + sizes["payload"] + 8, sizes["framed"])
