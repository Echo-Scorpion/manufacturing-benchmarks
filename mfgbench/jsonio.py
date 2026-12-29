"""Common UTF-8 boundary. Preserve object membership and reject ambiguous numbers."""

import json
import math


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


def load_json(data):
    if isinstance(data, bytes):
        data = data.decode("utf-8-sig")
    return json.loads(data, object_pairs_hook=_unique, parse_constant=_finite, parse_float=_finite)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(
        "utf-8"
    )


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def shape(obj, fields, name):
    if type(obj) is not dict or obj.keys() != set(fields.split()):
        raise ValueError(f"{name} requires exactly {fields}")


def integer(value, name, lower=0, upper=None):
    if type(value) is not int or value < lower or (upper is not None and value > upper):
        high = f"..{upper}" if upper is not None else " or greater"
        raise ValueError(f"{name} requires an integer {lower}{high}")
    return value
