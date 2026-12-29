"""Strict structural comparison. Missing keys are deliberately distinct from JSON null."""

from hashlib import sha256

from .jsonio import canonical


def digest(value):
    return sha256(canonical(value)).hexdigest()


def compare(expected, actual, path="$"):
    """Return the first discrepancy in contract order, or None for an exact match."""
    if type(expected) is not type(actual):
        return dict(path=path, expected=expected, actual=actual, reason="type")
    if isinstance(expected, dict):
        for field in expected:
            if field not in actual:
                return dict(
                    path=f"{path}.{field}",
                    expected=expected[field],
                    actual="<absent>",
                    reason="missing",
                )
            diff = compare(expected[field], actual[field], f"{path}.{field}")
            if diff:
                return diff
        if len(actual) != len(expected):
            extra = min(actual.keys() - expected.keys())
            return dict(
                path=f"{path}.{extra}",
                expected="<absent>",
                actual=actual[extra],
                reason="unexpected",
            )
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            return dict(path=path, expected=len(expected), actual=len(actual), reason="length")
        for i, (left, right) in enumerate(zip(expected, actual)):
            diff = compare(left, right, f"{path}[{i}]")
            if diff:
                return diff
    elif expected != actual:
        return dict(path=path, expected=expected, actual=actual, reason="value")
    return None


class InvalidComparison(ValueError):
    """The candidate failed a semantic check. Never convert this into a speedup."""

    def __init__(self, detail):
        self.detail = detail
        super().__init__(f"Invalid comparison at {detail['path']} ({detail['reason']})")


def require_equal(expected, actual, path="$"):
    # Typed equality is essential here. Python compares True equal to 1.
    diff = compare(expected, actual, path)
    if diff:
        raise InvalidComparison(diff)
