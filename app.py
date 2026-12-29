"""V1 compatibility entry. See python -m mfgbench for the full suite."""

import argparse
import sys
from pathlib import Path

from mfgbench.inventory import evaluate
from mfgbench.jsonio import encode, load_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--evidence", action="store_true")
    args = parser.parse_args()
    try:
        recipe = load_json((args.directory / "input.json").read_bytes())
        result = evaluate(recipe, evidence=args.evidence)
        sys.stdout.buffer.write(encode(result) + b"\n")
    except (ValueError, OSError, RecursionError) as exc:
        print(f"Invalid inventory packet: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
