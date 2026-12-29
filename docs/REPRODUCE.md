# Independent reproduction

## Clean first run

Use a checkout or extract the source ZIP under a fresh directory. Use Python 3.11 or later with SQLite. The suite has no runtime package dependencies for its JSON controls. Node 22.21.1 or a newer version with TypeScript stripping is necessary for independent-language checks. On Linux substitute `python3` for `python` where needed. For a five-row example and expected answer, see [Try five parts](../README.md#try-five-parts).

```sh
python -m mfgbench check
python -m mfgbench check --independent
python -m unittest discover -q
python tools/ci.py --record work/ci.json
```

The last command runs the original harness in both languages, exercises the test suite, builds a ZIP and wheel, checks the allowlist and hashes, and tests both distributions in isolated module directories. It also consumes an exported packet with the separate JavaScript client. The first-run clock covers ZIP extraction, checksum verification, interpreter startup and the independent check. The limit is 900 seconds. Provisioning runtimes and learning the software are outside the clock. The reduced `--python-only` gate is useful without Node but cannot establish independent interoperability.

To build deliverables only, run `python tools/package.py --out dist`. The deterministic ZIP includes a SHA256SUMS file. Both distributions include LICENSE and NOTICE. Use the wheel in a fresh virtual environment if preferred.

```sh
python -m pip install --no-index --no-deps dist/mfgbench-1.0.0-py3-none-any.whl
mfgbench check --independent
```

The source ZIP contains tests, workstation-independent tools and the unmodified v1 packet. The wheel includes the executable module, both language ports, samples, answer keys and the demo. It excludes local reports, personal settings and optional third-party binaries. A terminal with an older Python selected can use a versioned interpreter directly. The first-run and CI commands always use the active interpreter for child Python processes. The [build guide](RELEASE.md) covers metadata and reproduction checks.

## Verify data before measuring it

```sh
python -m mfgbench faults --output work/rejections.json
python -m mfgbench check --adapter columns+gzip --independent
python -m mfgbench scale --rows 500 --events 100 --export work/small --independent --output work/scale.json
python -m mfgbench verify-scale work/small
python -m mfgbench audit work/scale.json
```

The stream verifier regenerates the requested recipe and checks the exported manifest, line counts, byte counts and checksums. A full scale audit regenerates the large dataset, which takes longer than auditing a paired comparison. With `--independent`, a Node subprocess computes its own answers. Its elapsed time includes startup. The Python reference excludes subprocess startup. Neither duration establishes a language speed ranking.

For diagnostic runs, break one field only in a copy of the observed file. The grader should report the first bad event and value. Preserve the invalid output, diagnose it and start a new measurement. Never merge a failed or partial run into a successful one.

## Measure on each machine

Use a local directory with stable software and enough free memory. Record power mode, other heavy jobs and whether the machine is virtualized. Prefer an idle environment for adoption decisions. The suite records CPU family, permitted logical CPUs, RAM, operating system and runtime versions without recording a hostname or login. Keep one foreground measurement job per machine.

```sh
python tools/qualification.py core --out work/core
python tools/qualification.py profiles --out work/profiles
python tools/qualification.py calibration --out work/calibration
```

Each group creates new output only, runs its jobs sequentially and audits every result. A missing index or a failure marker leaves that group incomplete. Use `--smoke` in a separate directory for a quick command exercise. It cannot pass formal calibration. Keep the JSON observations for **every** trial. Use the same package and compare the source fingerprint across environments.

| Group | Boundary |
| --- | --- |
| core | Independently generate the default scale profile. Compare JSON and JSON with gzip on loopback and a paced connection. Repeat the most important reads with a second order seed. |
| profiles | Compare page widths 5 and 4,096, compressed columns, mixed labels and per-item serials. Measure two-revision storage and selective access. Include scheduled requests to expose late or dropped work. |
| calibration | Run ten positive controls and ten unchanged controls. The frozen decision method is in [METHOD.md](METHOD.md). |
| interop | Optional. Pass `--serializer-wheel`, `--native-site` and `--ccpack` with trusted local artifacts. Check the Rust-backed and portable readers, then compare three page operations with and without compression. No optional tool is required for the core. |

A source fingerprint covers runtime modules, cases, ports, browser files, original examples and answers. Distribution digests cover the complete ZIP and wheel. Different runtime fingerprints or mismatched plans require a new comparison. Report distinct machines separately. A one-CPU Linux guest and its Windows host are different execution classes on shared silicon. Neither proves behavior on other physical processors.

## Read the evidence

```sh
python -m mfgbench audit work/core/branch-office-17.json
python -m mfgbench report work/review.html --evidence work/core/loopback-17.json work/core/branch-office-17.json work/profiles/indexed.json work/calibration/controls.json
```

Every file passed to the report must be a supported evidence file. Group indexes, raw handoff packets and CI records have separate roles. The report recomputes the supported summaries before embedding them. It contains no application credentials or external URLs for fetching data.

For component counters, run `python -m mfgbench components --workload serial --candidate columns+gzip`. It times serialization, compression, decompression and decoding on an already prepared frame and checks each recovered decision. Wall time, process CPU time, per-stage allocation probes and rows per second have separate units. A no-op stage includes call and clock overhead. Component results cannot rank an end-to-end operation.

For a load diagnostic, use `python -m mfgbench load --profile branch-office --interval-ms 30 --deadline-ms 100`. Arrivals follow a fixed clock independent of prior completions. One worker admits requests in order and drops a request if its deadline passed before service. Late completions count against the deadline too. Waiting includes time occupied by the previous verifier. That cost is reported separately as harness time. Scheduled-to-view percentiles include completed requests only. Always inspect missed and dropped counts before discussing latency.

## Browser check

The interactive viewer uses modern JavaScript, BigInt, structuredClone and Web Crypto in a local secure context. The optional probe requires a locally available Node Playwright package and its matching headless Chromium. No browser, dependency or profile is installed by the suite.

```sh
python -m mfgbench browser --pairs 40 --capture work/screens --output work/browser.json --evidence work/core/loopback-17.json
python -m mfgbench audit work/browser.json
```

The probe runs the offline page at a phone width and the live page with keyboard and pointer input. It compares all displayed cells for every checkpoint on each built-in JSON and column path, tests an invalid confirmation, then retries. The server binds only 127.0.0.1. It uses temporary databases for at most four active replay sessions. A new history starts with a fresh projection. The server closes one HTTP connection after a durable commit. No production services participate.

Browser marks use milliseconds starting at the replay action. The first useful summary shows the requested identity, exact quantity state, job, requirement, decision and revision. The application verifies every row against the independent checkpoint digest, inserts that summary and gives it a chance to paint before creating the table. Element Timing records the visible text when available. The complete DOM mark ends after all 500 rows are inserted. A separate second-animation-frame observation is a scheduling proxy. It cannot prove every pixel was painted. An absent paint measurement stays absent. The browser transfer estimate for headers is distinct from measured response-body length.

## Release readiness

Keep one output directory per environment. Within each, use `ci.json` for the full CI record and `core`, `profiles` and `calibration` as the three exact group directory names. Use the same source ZIP for all runs. On a machine with Python and Node, verify the two sets with the following command. Append `--interop work/interop` to include that optional group.

```sh
python tools/review.py work/native work/guest --browser work/browser.json --out work/review.json
python tools/check_controls.py work/native/calibration/controls.json work/guest/calibration/controls.json --output work/sensitivity.json
```

The first command reads the actual observations and rebuilds the distribution digests. It requires distinct machine classes, all packaged tests with zero skips, the correct default scale recipe, both formal calibration passes and at least 40 browser pairs with actual useful-row paint evidence in every paired trial. A group index that omits one expected run is incomplete, regardless of how well the remaining measurements performed. Allow time for the scale regeneration on both inputs.

The second command independently recalculates the control verdicts using only the standard library and retains the trial details. Run it after the full audit. It exits nonzero if either the actual waits or the diagnostic with timer overshoot removed misses the detection or false-improvement target.

Deterministic gates belong on ordinary changes. Scheduled load, calibration, browser timings and optional codecs belong on controlled runners. The local commands require no hosted account and do not publish. Keep independently obtained examples and external reference answers outside the package until provenance, ownership and suitability are reviewed. A successful local gate does not authorize deployment.
