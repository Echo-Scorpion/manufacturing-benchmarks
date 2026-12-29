# Data provenance and dependencies

All bundled part identifiers, jobs, event histories, quantities, drawings and decisions are fictional. No customer, production, commercial or third-party dataset supplies these values. The small inputs are part of the specification. The large streams are regenerated on demand.

| Input | Source and independent check |
| --- | --- |
| [Six inventory inputs](../examples/) and [answers](../expected/) | Small fixed parameters exercise the [v1 formulas](../SPEC.md). Python and the [independent TypeScript implementation](../ports/inventory.mts) both read the parameters. The verifier checks the frozen answers and verifies input preservation. |
| [Two receipts](../mfgbench/cases/twins.json) | Equal totals conceal a different covered job. The required job IDs are listed separately in the fixture. |
| [Delivery history](../mfgbench/cases/stream.json) | A fictional receipt and a table of ten checkpoints define what can be visible. An independent JavaScript reader consumes the messages. Keep the expected history outside that reader. |
| [Business examples](../mfgbench/cases/families.json) and [posting history](../mfgbench/cases/stock-history-017.json) | Literal movements, effective days, quantities and queues are the full inputs. Hand-check the [case rules](RECIPES.md#business-workloads). Independent SQL checks cover the late ledger, BOM and demand queue. |
| [Drawing revisions](../mfgbench/cases/documents.json) | The small drawing consists of literal UTF-8 text. The larger profile generates its own repeated and dense pages from [the drawing recipe](RECIPES.md#drawing-revisions). |
| [Factory-1 fingerprint](../mfgbench/cases/factory-1.json) | Both [Python](../mfgbench/scale.py) and [JavaScript](../ports/scale.mjs) implement the [documented stream order](RECIPES.md#factory-1-scale-stream). The committed file records counts and fingerprints, not a large generated export. |

To reproduce a small physical dataset with Python and Node, use a fresh directory.

```sh
python -m mfgbench scale --rows 500 --events 100 --independent --export work/sample --output work/sample.json
python -m mfgbench verify-scale work/sample
```

The second command regenerates the recipe and checks line counts, byte counts and digests. It should return `verified` set to true. Keep local exports and machine-specific timing records outside the repository. An altered recipe requires a new independent answer and a clear version boundary.

## What is distributed

The source ZIP and wheel contain project code, original fixtures, the local viewer, [LICENSE](../LICENSE) and [NOTICE](../NOTICE). Python with SQLite supplies the baseline. The independent port uses Node built-ins. The project includes no vendored runtime, npm dependency tree, third-party codec, font, artwork or captured external document.

The following integrations are optional and installed or supplied separately.

- The Arrow JSON profile uses the [Apache Arrow integration format](https://arrow.apache.org/docs/format/Integration.html) with a separate presence vector. The binary IPC adapter needs [PyArrow](https://arrow.apache.org/docs/python/).
- The browser probe needs [Playwright and its matching Chromium](https://playwright.dev/docs/browsers). The offline report can be opened without them.
- The `serde`, `serde-native` and `+ccpack` paths are interfaces for caller-supplied tools. They are not downloads or bundled implementations. Check the origin and terms of any chosen tool. Use [a custom adapter](ADAPTERS.md#bring-a-local-adapter) or the built-in JSON and column paths without these tools.
- The repository workflow uses pinned GitHub Actions for checkout and runtime setup. They are outside the project distributions.

[DataFusion SQL logic tests](https://github.com/apache/datafusion/blob/main/datafusion/sqllogictest/README.md) and [stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html) are further reading. This suite does not redistribute their source or test data. External implementations, data and documentation remain subject to their own licenses. The project makes no claim to rights in those materials.
