# How a comparison earns a verdict

The decision policy for the first qualification run is **paired-1**. Run it independently in each environment. Never average timings across different machines or divide component throughput to estimate an end-to-end gain.

## What gets measured

The primary operation starts with requesting one inventory page and ends with a complete, validated text view of 500 rows. It uses one outstanding request, a warm in-memory SQLite projection, a fresh reader with the stated history, and one already connected IPv4 loopback TCP socket pair. Database creation, seeding and connection time are separate observations. No overlapping pipeline stages are assumed.

| Event | Previous state | Requested result | Rows sent |
| --- | --- | --- | --- |
| fresh | empty reader | page one at 10 | 500 |
| confirmed | same page at 10 | same contents, new request | 0 |
| turn | page one at 10 | page two at 10 | 500 |
| delta | page one at 10 | page one at 11 | 1 |
| resync | empty reader | page one at 11 | 500 |
| generated | empty reader, new projection | page one at 10, including generation | 500 |

The default fixture is two pages of 500. Use `--page-size` to vary that width from 2 to 4,999 with two complete pages. For `generated` the clock includes a new in-memory database, table creation and seeding for every operation. The query stage includes closing that database. Compare it with `fresh` to isolate the extra cost of creating the projection. Calibration always uses the 500-row warm-projection case.

The path sends a request and response with a four-byte unsigned big-endian length on each. The server reads revision, total and page in one transaction, projects rows, chooses the same protocol for both arms, serializes, optionally compresses and sends the reply. The reader decompresses, decodes, checks ownership, order, shape, tag and revision, materializes the page and computes job decisions. The first-useful-row mark requires an actual identity, label, quantity state, linked job, requirement, decision and revision. No partial or unverified row qualifies. A second metric includes all text rows and the final release barrier. Browser paint has a separate boundary.

**Loopback** is a local round trip. **Branch-office** is the same connection with a minimum elapsed time in each direction of 4 ms plus framed application bytes divided by 1,250,000 bytes per second. It models a serial 10 Mbit/s link without loss, TLS, HTTP overhead or competing traffic. Both transfer counters include the bytes in the request. Response payload counts exclude the request and both lengths. Neither figure estimates physical network bytes.

Report wall time by stage and process CPU time by operation in nanoseconds. The operating system may report a zero CPU delta on short operations. Each arm has a separate, untimed Python allocation probe covering reader setup through rendering. Process peak resident memory includes the interpreter, setup and correctness checks, excludes children and may include earlier operations in the same process. External commands incur startup and file exchange on every call. Their CPU and peak memory need separate measurement. Disclose optional client versions or artifact hashes.

## Admission and pairing

1. Pass both arms through the full ten-checkpoint recovery history against the independent oracle. Compare exact JSON types, membership, values, array order, jobs, revisions, visibility and effects. Never use a candidate as its own baseline.
2. Use three warm-up pairs and forty measured pairs per event by default. Initialize identical reader history for each invocation. Within each two-pair block the low bit of the first SHA-256 byte of UTF-8 `pairs/1:{seed}:{block}` chooses the first order. Zero starts with the baseline. Reverse that order for the second pair. Each event adds two to the seed, with one extra for warm-up. Keep warm-ups in the evidence and exclude them from summaries.
3. After the timer, compare each message, the visible decisions, the first line and every displayed line with the expected result. Preserve all observations, including slow ones. Abort on a discrepancy. A failure, omitted pair, reordered sample or incomplete proof withholds the verdict. Investigate separately before repeating. Never filter failed rows and report the remainder as successes.
4. Report median, median absolute deviation, range, observation count, nearest-rank p95 at 40 or more observations and p99 at 200 or more. Tail estimates near these cutoffs are descriptive. Use longer runs to compare rare delays.

## Classification

The primary ratio is candidate time divided by baseline time. Report both the median within-pair change and the change between the two medians with the baseline as denominator. At least 20 pairs are required. A two-sided exact sign test of non-tied pairs must give p at most 0.01 and both median changes must agree on at least 10 percent in the same direction. Otherwise the result is inconclusive. Report a slowdown meeting the rule as a regression.

A faster result becomes a tradeoff if the first useful row regresses, fewer than 40 pairs are available, either p95 worsens by over 10 percent, framed bytes grow by over 10 percent, or peak traced allocation grows by over 10 percent. Otherwise it is an improvement within the measured conditions. This is a screening rule for one declared event. Serial dependence, multiple comparisons and concurrent activity can affect its reliability. Repeat with independent seeds and examine between-run spread before adoption.

## Sensitivity check

Use ordinary JSON in both arms for 10 unchanged trials and 10 positive controls. The default order seed is 719. The same two-pair order generator interleaves trials with and without an imposed delay. Each trial has a new database and connection, 3 warm-up pairs and 40 measured fresh-page pairs on the branch-office profile. Use a distinct order seed for each block.

After the complete text view has been calculated, delay release of each positive-control candidate by one quarter of **its own measured elapsed time so far**, rounded down to the nearest nanosecond. Wait on the real clock. Retain the requested delay, actual wait including scheduler overshoot and unaltered timestamps as elapsed durations. No latency is added to the first row. Warm-ups and unchanged controls receive no imposed delay.

Pass only when at least 9 of 10 positive trials are classified as regressions and **zero** unchanged trials are classified as faster by the primary rule, even if a tradeoff would have vetoed a claim. Also report false regressions. This measures sensitivity on the declared text delivery path. It establishes neither a production performance guarantee nor a browser slowdown threshold.

### Sensitivity to scheduling and order

The separate [control checker](../tools/check_controls.py) derives the sign-test probability independently and reports the actual delay distribution. It also removes the release stage from both arms and adds back only the requested wait. If the adjusted verdict depends on extra scheduler delay, withhold a claim about a precise 25% penalty. Keep actual and adjusted observations distinct.

Forty pairs use 20 independent order draws. A periodic disturbance can make the two pairs in a four-operation block move together. A further diagnostic sums each arm's two observations within the block, then applies the same sign test and median rule to 20 paired block totals. It may have less power. Treat disagreement as a reason to examine drift and repeat on a controlled machine. This diagnostic does not replace the original decision rule.

## Verification and limits

Record raw measurements, the environment and a source fingerprint. An evidence checksum detects accidental edits. It cannot attest to the origin of a result. Anyone can rerun the declared workload. Offline audit checks schedules, stage sums, sample counts, logical equality, held delays, eligibility and recomputed summaries. For strong evidence, reproduce on another controlled runner. Synthetic data, simulated bandwidth and tests sharing physical hardware have limited external validity.

For paired, scheduled and component measurements, hash each serialized and transmitted response after its timer stops. Retain one actual gzip member in Base64 on the first warm-up of each gzip arm. The audit decodes that member, verifies the length, trailer and both digests, then checks every sample against the same bytes. This avoids assuming two zlib builds must compress identically. For JSON, columns and Arrow integration JSON, the audit also reconstructs the serialized response using the independent answer. Third-party binary codecs require the original adapter for a fresh end-to-end replay. A custom adapter may use variable wire bytes of the same length. In all cases the measured run verifies each recovered answer.
