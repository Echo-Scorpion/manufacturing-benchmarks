"""Admit a comparison only when the entire observed trajectory matches the oracle."""

from copy import deepcopy
from .audit import compare
from .replay import expected_history, run_history


def grade(truth, observed, *, side="candidate"):
    if not truth:
        raise ValueError("no reviewed checkpoints")
    if type(observed) is not list:
        raise ValueError("expected a chronological list")
    for i, frame in enumerate(truth):
        path = f"$[{i}]"
        if i >= len(observed):
            error = dict(
                path=path, reason="missing event", expected=frame["event"], actual="<absent>"
            )
        else:
            error = compare(frame, observed[i], path)
        if error:
            return dict(
                benchmark_allowed=False, side=side, checked=i + 1, event=frame["event"], **error
            )
    if len(observed) != len(truth):
        return dict(
            benchmark_allowed=False,
            side=side,
            checked=len(truth),
            event="trailing",
            path="$",
            reason="length",
            expected=len(truth),
            actual=len(observed),
        )
    return dict(benchmark_allowed=True, checked=len(truth))


def fault_trial():
    truth = expected_history()
    control = run_history()
    if not grade(truth, control)["benchmark_allowed"]:
        raise ValueError("unmutated control failed")
    cases = [
        ("lost sign", 0, 0, "on_hand", "0.375000"),
        ("lost zero padding", 0, 0, "part", "1"),
        ("unicode substitution", 0, 1, "label", "Rail, O"),
        ("null omitted", 0, 1, "on_hand", ...),
        ("absent made null", 0, 2, "on_hand", None),
        ("zero made null", 0, 3, "on_hand", None),
        ("wrong scalar", 0, 3, "on_hand", 0),
        ("wrong scale", 0, 3, "on_hand", "0.0"),
        ("job relinked", 0, 4, "job", "J0001"),
        ("demand changed", 1, 6, "required", 8),
        ("unconfirmed page", 1, None, "outcome", "page"),
        ("wrong page", 2, None, "page", 1),
        ("wrong turn", 2, 0, "part", "0001"),
        ("bool as int", 3, None, "effects", False),
        ("phantom success", 4, None, "pending", False),
        ("uncommitted", 4, None, "effects", 0),
        ("double apply", 5, None, "effects", 2),
        ("revision skipped", 5, None, "revision", 12),
        ("decision unchanged", 5, 1, "decision", "unknown"),
        ("old generation", 6, None, "generation", 4),
        ("late snapshot", 6, 1, "on_hand", None),
        ("stale accepted", 7, None, "outcome", "applied"),
        ("lost receipt", 8, None, "effects", 0),
        ("access retained", 9, None, "revision", 11),
    ]
    results = []

    def reject(name, history, index):
        finding = grade(truth, history)
        if finding["benchmark_allowed"] or finding["checked"] != index + 1:
            raise AssertionError(f"{name} went undetected at its first occurrence")
        results.append(dict(name=name, **finding))

    for name, index, row, key, value in cases:
        history = control.copy()
        target = history[index] = deepcopy(control[index])
        if row is not None:
            target = target["rows"][row]
        if value is ...:
            del target[key]
        else:
            target[key] = value
        reject(name, history, index)

    history = control.copy()
    history[5] = deepcopy(control[5])
    rows = history[5]["rows"]
    for field in ("on_hand", "decision"):
        rows[1][field], rows[5][field] = rows[5][field], rows[1][field]
    reject("same counts, wrong covered job", history, 5)
    reject("dropped final checkpoint", control[:-1], 9)
    reject("reordered pages", control[:2] + [control[3], control[2]] + control[4:], 2)
    history = control.copy()
    history[6] = dict(control[6], rows=control[6]["rows"][:-1])
    reject("truncated then recovered", history, 6)
    return results
