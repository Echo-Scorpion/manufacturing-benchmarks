# Manufacturing Benchmark Dataset

[![Correctness and packaging on main](https://github.com/Echo-Scorpion/manufacturing-benchmarks/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Echo-Scorpion/manufacturing-benchmarks/actions/workflows/ci.yml) · [Apache-2.0](LICENSE)

**Can a faster inventory refresh cover the wrong job?** In the [six-part example](mfgbench/cases/twins.json), two alternative receipts produce identical stock totals and shortage counts. Only one supplies job `J0002`.

| Receive three units of | Known total | Revision | Covered / short / unknown | Job covered |
| --- | ---: | ---: | --- | --- |
| `0002` | 2.75 | 11 | 1 / 3 / 2 | `J0002` |
| `0006` | 2.75 | 11 | 1 / 3 / 2 | `J0006` |

The [inventory check](mfgbench/checks.py) compares the identity of each covered job before any timing begins.

Generate fictional manufacturing data from [documented recipes](docs/RECIPES.md), compare exact answers in Python and TypeScript, then benchmark ordinary JSON against alternatives. [Data provenance](docs/PROVENANCE.md) explains what is generated, how the answers are checked and which components are optional.

## Try five parts

Use a checkout or extract the source ZIP. Run from its root with Python 3.11 or later and SQLite. Python's standard library is enough for this example. Use `python3` if that is your local interpreter name.

```sh
python app.py examples/01-update-null
python verify.py --run python app.py
```

The [input](examples/01-update-null/input.json) receives exactly three units of part `0002`. Its job `J0002` becomes covered. Part `0003` still omits the quantity and `0004` still has an explicit zero. Compare the `after` object with this excerpt from the [complete answer](expected/01-update-null.json).

```json
{
  "known_micro": 2750000,
  "nulls": 0,
  "absent": 1,
  "covered": 1,
  "short": 3,
  "unknown": 1
}
```

The original `rows` retain their starting values, including the null for `0002`. The final revision is 11. Run `python app.py --evidence examples/01-update-null` to see the updated rows and individual job decisions. The verifier ends with `6/6 implementation cases matched.`

To check the separate six-part comparison above, run `python -m mfgbench check --suite inventory-v1`. Look for `equal_totals_different_jobs` set to `true` under `passed`. The [recipe](docs/RECIPES.md#inventory-v1) explains how to derive both answers.

## Check another implementation

With Node.js 22.21.1 or a newer runtime with native TypeScript support, run the independent [TypeScript implementation](ports/inventory.mts). It requires no npm install.

```sh
python verify.py --run node ports/inventory.mts
python -m mfgbench check --independent
```

Expect six matches again. The second command compares 64 inputs including the six originals, checks the 500-row delivery history in JavaScript and exercises the domain examples. Its JSON result includes `corruptions_blocked` equal to 28. A mismatch exits nonzero. To check all workloads with Python alone, use `python -m mfgbench check`.

## Replay a lost reply

```sh
python -m mfgbench report work/replay.html
```

Open `work/replay.html` locally. Choose **Recover receipt** and search for **J0002**. Its three units must remain visible through **Late response** and **Stale update**. Under **Test cases**, switch between the two receipts and watch which job is covered. The report works offline. If the file already exists, choose a new filename to preserve previous results.

For live delivery, run `python -m mfgbench serve`, open the printed loopback address and stop with Ctrl+C. The local server deliberately drops one reply after committing the receipt.

## Install or build

Running from source needs no installation. To install the CLI, use a fresh virtual environment and build from the repository without a package index.

```sh
python -m pip install --no-index --no-deps --no-build-isolation .
mfgbench check
```

To build a deterministic source ZIP and Python wheel, run `python tools/package.py --out dist` with a fresh destination. See [reproduction](docs/REPRODUCE.md) for installation from the wheel and [release preparation](docs/RELEASE.md) for verification. No package registry is required.

## Choose a workload

| Question | Where to start |
| --- | --- |
| Was a field absent, null or exactly zero? | [Inventory v1](SPEC.md) and [six examples](examples/) |
| Did a duplicate command, stale response or lost reply change the wrong job? | [Ten checkpoints and the reader contract](docs/ADAPTERS.md#consume-the-erp-packet) |
| Which posting was visible at a given watermark? | [Late-posting ledger](mfgbench/cases/stock-history-017.json) |
| Which parts and slots were required on the order date? | [BOM revisions, skewed demand, kits, cut lists and slot identity](docs/RECIPES.md#business-workloads) |
| Can a reader recover selected drawing pages and both revisions? | [Drawing revisions](docs/RECIPES.md#drawing-revisions) |
| Will two generators produce identical byte streams? | [Factory-1 scale stream](docs/RECIPES.md#factory-1-scale-stream) |

Start small before attempting the full million-row stream. The default full scale run replays 100,000 events and keeps fingerprints. An optional full export needs about 237 MB.

```sh
python -m mfgbench replay --case stock-history-017
python -m mfgbench scale --rows 500 --events 100 --independent --output work/small.json
python -m mfgbench audit work/small.json
```

## Measure equivalent deliveries

```sh
python -m mfgbench compare --baseline json --candidate json+gzip --profile branch-office --output work/paired.json
python -m mfgbench audit work/paired.json
python -m mfgbench report work/results.html --evidence work/paired.json
```

Both arms must pass the same recovery history. The default trial measures 40 pairs per operation, including fresh pages, confirmations, page turns, one-row changes and resynchronization. Inspect first useful row, complete view, tail latency, framed bytes and memory together. Prepared codec throughput and browser paint have separate measurements.

The branch-office profile adds controlled pacing on loopback. The fictional workloads cannot establish production throughput, browser performance or an ERP release decision. Read the [measurement rules and limitations](docs/METHOD.md) before interpreting a result. To test another database or encoder, follow the [adapter guide](docs/ADAPTERS.md).

## Contribute

Run `python tools/ci.py` with Python and Node to check the examples, unit tests, clean distributions and independent reader. See [Contributing](CONTRIBUTING.md) for reproducible fixtures and [Security](SECURITY.md) for private reporting. Keep business exports and machine-specific observations out of submissions.

## License

Copyright 2026 Echo-Scorpion. Distributed under the [Apache License 2.0](LICENSE) (`Apache-2.0`). See [NOTICE](NOTICE) and [provenance and dependencies](docs/PROVENANCE.md). External tools and third-party data retain their own terms.
