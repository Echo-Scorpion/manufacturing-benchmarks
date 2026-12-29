"""Small independently checkable manufacturing decisions. Units are whole pieces or mm."""

from collections import Counter, defaultdict
from .jsonio import integer


def stock_history(opening, moves):
    if set(opening) != {"A", "T", "B"} or any(type(n) is not int for n in opening.values()):
        raise ValueError("expected opening quantities at A, T and B")
    balances = opening.copy()
    history, seen = [], {}
    for key, source, target, amount in moves:
        integer(amount, "quantity", 1)
        if source == target or any(v is not None and v not in balances for v in (source, target)):
            raise ValueError("invalid movement")
        intent = source, target, amount
        if key in seen:
            if seen[key] != intent:
                raise ValueError("conflicting movement")
            status = "duplicate"
        else:
            if source is not None:
                balances[source] -= amount
            if target is not None:
                balances[target] += amount
            status = "applied"
            seen[key] = intent
        history.append([key, status, balances["A"], balances["T"], balances["B"]])
    return history


def bom_revisions(versions, orders):
    by_part = defaultdict(dict)
    for part, start, children in versions:
        integer(start, "effective day")
        if start in by_part[part] or not children:
            raise ValueError("ambiguous or empty assembly")
        by_part[part][start] = children
    results = []
    for order, day, root, count in orders:
        integer(day, "order day")
        integer(count, "batch", 1)
        if root not in by_part:
            raise ValueError("unknown root")
        used, leaves = {}, Counter()
        pending = [(root, count, ())]
        while pending:
            part, units, ancestors = pending.pop()
            if part in ancestors:
                raise ValueError("BOM cycle")
            if part not in by_part:
                leaves[part] += units
                continue
            effective = max((s for s in by_part[part] if s <= day), default=None)
            if effective is None:
                raise ValueError("no effective revision")
            used[part] = effective
            for child, quantity in by_part[part][effective].items():
                pending.append((child, units * integer(quantity, "factor", 1), (*ancestors, part)))
        results.append([order, used, dict(leaves)])
    return results


def allocate(available, held, queue):
    if available.keys() != held.keys():
        raise ValueError("stock/hold keys differ")
    stock = {
        p: max(0, integer(n, "gross", -(10**12)) - integer(held[p], "hold"))
        for p, n in available.items()
    }
    output, seen = [], set()
    for job, part, required in queue:
        if part not in stock or job in seen:
            raise ValueError("unknown part or duplicate job")
        seen.add(job)
        take = min(stock[part], integer(required, "required", 1))
        stock[part] -= take
        output.append([job, take, required - take, stock[part]])
    return output


def lineage(accepted, installed):
    return [
        [slot, accepted.get(slot), installed.get(slot)]
        for slot in sorted(accepted.keys() | installed.keys())
        if accepted.get(slot) != installed.get(slot)
    ]


def kit_handoff(need, pack, ceil_multiplier, cutoff, events, kits, machine_free):
    integer(need, "need", 1)
    multiple = integer(pack, "pack", 1) * integer(ceil_multiplier, "multiple", 1)
    ordered = ((need + multiple - 1) // multiple) * ceil_multiplier
    received = cleared = at_cutoff = 0
    arrival = ready = None
    previous = -1
    for t, add, approve in events:
        if integer(t, "event time") < previous:
            raise ValueError("out-of-order receiving")
        previous = t
        received += integer(add, "received")
        cleared += integer(approve, "cleared")
        if cleared > received:
            raise ValueError("cleared before arrival")
        if t <= cutoff:
            at_cutoff = cleared
        if arrival is None and received >= need:
            arrival = t
        if ready is None and cleared >= need:
            ready = t
    jobs = []
    for job, checked, duration in kits:
        if ready is None or checked < ready:
            raise ValueError("handoff before material is usable")
        start = max(checked, machine_free)
        finish = start + integer(duration, "duration", 1)
        jobs.append([job, start, start - machine_free, finish])
        machine_free = finish
    return dict(
        order_packs=ordered,
        received_at=arrival,
        usable_at=ready,
        cleared_at_cutoff=at_cutoff,
        jobs=jobs,
    )


def cut_list(stock, trim, kerf, demand, plans):
    # One item per demand ID. The stock is trimmed at both ends.
    result = []
    for plan in plans:
        counts = Counter(plan)
        if not counts.keys() <= demand.keys():
            raise ValueError("unknown cut")
        missing = sorted(demand.keys() - counts.keys())
        excess = sorted((counts - Counter(demand.keys())).elements())
        offcut = stock - 2 * trim - max(0, len(plan) - 1) * kerf - sum(demand[p] for p in plan)
        result.append([offcut >= 0 and not missing and not excess, offcut, missing, excess])
    return result


SOLVERS = {
    "stock-history": stock_history,
    "bom-revisions": bom_revisions,
    "skewed-demand": allocate,
    "slot-lineage": lineage,
    "kit-handoff": kit_handoff,
    "cut-list": cut_list,
}


def solve(name, inputs):
    if name not in SOLVERS:
        raise ValueError("unknown workload")
    return SOLVERS[name](**inputs)
