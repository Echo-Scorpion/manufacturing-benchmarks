"""Independent sensitivity readback. Read the raw controls using only Python.

Reclassify actual elapsed observations and a diagnostic with release overshoot removed.
The diagnostic is never substituted for a failed actual trial.
"""

from fractions import Fraction
from hashlib import sha256
from json import dumps, loads
from math import comb, ceil
from pathlib import Path
from statistics import median


def check(ok, problem):
    if not ok:
        raise ValueError(problem)


def quantiles(values):
    a = sorted(values)
    return dict(
        count=len(a), minimum=a[0], median=median(a), p95=a[ceil(len(a) * 0.95) - 1], maximum=a[-1]
    )


def direction(pairs):
    """Re-derive sign test by summing the probability of equally extreme outcomes."""
    a, b = zip(*pairs, strict=True)
    ratios = [Fraction(y, x) for x, y in pairs]
    up, down = sum(q > 1 for q in ratios), sum(q < 1 for q in ratios)
    n = up + down
    extreme = abs(up - down)
    count = sum(comb(n, i) for i in range(n + 1) if abs(2 * i - n) >= extreme)
    probability = Fraction(count, 2**n)
    central = Fraction(median(map(Fraction, b)), median(map(Fraction, a)))
    typical = median(ratios)
    result = "inconclusive"
    if len(pairs) >= 20 and probability <= Fraction(1, 100):
        if min(central, typical) >= Fraction(11, 10):
            result = "regression"
        elif max(central, typical) <= Fraction(9, 10):
            result = "improvement"
    return dict(
        decision=result,
        between_pct=float(100 * (central - 1)),
        paired_pct=float(100 * (typical - 1)),
        p=float(probability),
    )


def block_direction(pairs):
    """One observation per independent order draw. Sum the AB and BA measurements."""
    check(len(pairs) % 2 == 0, "partial order block")
    return direction(
        [(a + c, b + d) for (a, b), (c, d) in zip(pairs[::2], pairs[1::2], strict=True)]
    )


def verify_order(observations, seed):
    for start in range(0, len(observations), 4):
        bit = sha256(f"pairs/1:{seed}:{start // 4}".encode()).digest()[0] & 1
        expected = ["baseline", "candidate", "candidate", "baseline"]
        if bit:
            expected = ["candidate", "baseline", "baseline", "candidate"]
        check(
            [x["arm"] for x in observations[start : start + 4]] == expected, "incorrect order block"
        )


def answer(path):
    raw = path.read_bytes()
    evidence = loads(raw)
    design = evidence["design"]
    check(evidence["format"] == "calibration/1" and evidence["trials"] == 10, "ten trials required")
    for key, value in dict(
        profile="branch-office",
        page_size=500,
        pairs=40,
        warmup=3,
        seed=719,
        events=["fresh"],
        policy="paired-1",
    ).items():
        check(design[key] == value, key)
    check(all(arm["adapter"] == "json" for arm in evidence["arms"].values()), "unmatched codec")
    results, penalties, errors, durations = [], [], [], []
    for block, expected in zip(evidence["blocks"], evidence["summary"]["outcomes"], strict=True):
        plan = block["plan"]
        applied = plan["penalty_pct"]
        check(applied in (0, 25), "unexpected penalty")
        actual, without_overshoot = [], []
        observations = block["data"]["measured"]
        check(len(observations) == 80, "incomplete trial")
        verify_order(observations, plan["seed"])
        for i in range(40):
            pair = observations[2 * i : 2 * i + 2]
            check(all(q["pair"] == i + 1 for q in pair), "mismatched pair")
            samples = {q["arm"]: q["sample"] for q in pair}
            x, y = samples["baseline"], samples["candidate"]
            check(
                x["bytes"] == y["bytes"]
                and x["proof"] == y["proof"]
                and x["rows"] == y["rows"] == 500,
                "different work",
            )
            for arm, mark in samples.items():
                check(sum(mark["ns"].values()) == mark["complete_ns"], "clock split")
                elapsed = mark["complete_ns"] - mark["ns"]["release"]
                need = elapsed // 4 if applied and arm == "candidate" else 0
                check(need == mark["hold_ns"] <= mark["ns"]["release"], "wrong hold")
            elapsed = y["complete_ns"] - y["ns"]["release"]
            actual.append((x["complete_ns"], y["complete_ns"]))
            # Both timers stop at the completed view, plus only the prescribed delay.
            without_overshoot.append(
                (x["complete_ns"] - x["ns"]["release"], elapsed + y["hold_ns"])
            )
            if applied:
                penalties.append(100 * y["ns"]["release"] / elapsed)
                errors.append(y["ns"]["release"] - y["hold_ns"])
                durations.append(y["hold_ns"])
        real, exact = direction(actual), direction(without_overshoot)
        check(real["decision"] == expected["decision"], "sign-test disagreement")
        check(abs(real["p"] - expected["sign_p"]) < 1e-14, "p-value disagreement")
        results.append(
            dict(
                trial=plan["trial"],
                penalty=applied,
                actual=real,
                exact=exact,
                blocks=block_direction(actual),
                exact_blocks=block_direction(without_overshoot),
            )
        )
    check(
        sorted((r["trial"], r["penalty"]) for r in results)
        == [(i, p) for i in range(1, 11) for p in (0, 25)],
        "missing controls",
    )

    def classify(key):
        def count(added, verdict):
            return sum(r["penalty"] == added and r[key]["decision"] == verdict for r in results)

        return dict(
            detected=count(25, "regression"),
            false_improvements=count(0, "improvement"),
            false_regressions=count(0, "regression"),
        )

    return dict(
        machine=evidence["environment"]["machine_class"],
        raw_sha256=sha256(raw).hexdigest(),
        actual=classify("actual"),
        exact=classify("exact"),
        blocks=classify("blocks"),
        exact_blocks=classify("exact_blocks"),
        actual_penalty_pct=quantiles(penalties),
        requested_ns=quantiles(durations),
        overshoot_ns=quantiles(errors),
        trials=results,
    )


def self_test():
    check(direction([(10, 11)] * 40)["decision"] == "regression", "inclusive threshold")
    check(direction([(10, 9)] * 40)["decision"] == "improvement", "downward threshold")
    check(direction([(10, 10)] * 40)["decision"] == "inconclusive", "all ties")
    check(direction([(10, 11), (10, 9)] * 20)["decision"] == "inconclusive", "balanced control")
    check(direction([(80, 100)] * 40)["decision"] == "regression", "overshoot example")
    check(direction([(80, 75)] * 40)["decision"] == "inconclusive", "overshoot removed")
    cycle = [(100, 70)] * 30 + [(70, 100)] * 10
    check(direction(cycle)["decision"] == "improvement", "paired screen")
    check(block_direction(cycle)["decision"] == "inconclusive", "block sensitivity")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="controls.json from each qualified run")
    parser.add_argument("--output", type=Path, help="new JSON file for this readback")
    options = parser.parse_args()
    self_test()
    reports = [answer(path) for path in options.files]
    if options.output:
        with options.output.open("x", encoding="utf8") as target:
            target.write(dumps(reports, indent=2) + "\n")
    else:
        print(dumps(reports, indent=2))
    if not all(
        data[key]["detected"] >= 9 and data[key]["false_improvements"] == 0
        for data in reports
        for key in ("actual", "exact")
    ):
        raise SystemExit(1)
