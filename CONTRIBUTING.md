# Contributing to Manufacturing Benchmark Dataset

A good change lets a second team work out the answer without running the implementation being measured.

The [code of conduct](https://github.com/Echo-Scorpion/manufacturing-benchmarks/blob/main/CODE_OF_CONDUCT.md) covers participation in issues, benchmark discussions and reviews.

## Start from a small case

1. Run the [five-part example](README.md#try-five-parts). Read the [contract](SPEC.md) and the [recipe for the workload](docs/RECIPES.md) you want to change.
2. Write the smallest fictional input that distinguishes the old and new behavior. Work out the expected answer independently. Include the part or job, quantity state, revision and event that make the difference.
3. Add a regression test before changing the implementation. Keep decision logic separate from loading, timing and display. Preserve the six v1 examples. Use a versioned recipe for a new interpretation.
4. If a public interface changes, update the guide, example, Python implementation and independent reader where applicable. Add new distribution files and test modules explicitly in [the package manifest](tools/package.py).

To try a new database or transport without modifying this project, use [the adapter contract](docs/ADAPTERS.md). Bring the same expected history to both sides and keep it separate from the reader.

## Run checks

Use Python 3.11 or later with SQLite. For the full check use Node 22.21.1 or a newer version with native TypeScript support. No npm install is needed.

```sh
python verify.py --run python app.py
python verify.py --run node ports/inventory.mts
python -m unittest discover -q
python tools/ci.py
```

The last command includes both adapters, the test suite and isolated ZIP and wheel checks. If Node is missing or too old, use `python tools/ci.py --python-only` and identify the skipped independent checks in the pull request. For a distribution change, also follow [the build checklist](docs/RELEASE.md). Avoid interpreting CI durations as benchmark evidence.

## Submit a reproducible change

- Name the case, expected decision and first relevant mismatch. Include the exact verification commands and any skipped check. If the change affects performance, report equivalent work, environment class, sample counts, variation and failures using the [measurement method](docs/METHOD.md).
- Use only fictional, redistributable examples. Keep runs in `work/` and builds in `dist/`. Review `git diff --cached` and `git status --short`. The top-level ignore rules intentionally limit new paths. Review them when adding a directory.
- Describe the source and terms for any new data, code or dependency in [provenance](docs/PROVENANCE.md). Retain applicable third-party notices. Submit only material you have the right to contribute under [Apache-2.0](LICENSE).
- Do not attach unredacted reports, local paths, customer exports, secrets or third-party binaries. For sensitive issues, use the [security policy](SECURITY.md).
