# Inventory v1 · Generate a repeatable manufacturing workload

**Question.** Can independent programs generate, transmit and recover the same manufacturing rows, page boundaries and business results? This small data contract is designed to expose loss of identity, decimal precision, nullable fields and revision state. The reference answers come before timing.

## Recipe v1

Read `input.json`. Require `version = 1`, integer `seed` from 0 through 8, `count` from 0 through 9999, positive integer `page_size`, nonnegative integer `revision` and either a null or single `patch`. Source data is generated from these values. Do not use a runtime-specific pseudorandom generator, system clock or current locale.

For each zero-based index `i` from 0 through `count - 1`, keep the original generation order.

1. Set `part` to `i + 1` padded with leading zeros to four digits. Create a job with ID `J` followed by that part ID, its `part`, and `required` equal to `1 + ((seed + i) mod 3)` whole units.
2. Look up the label and the initial `on_hand` field by the remainder below. All supplied amounts use decimal strings with exactly six fractional digits and a leading minus only for negative amounts. Calculate with integer millionths. Zero has no sign.
3. Build `pages` as consecutive arrays of part IDs cut at the requested page size. Include a short final page. Zero rows produce zero pages. Preserve the exact Unicode and punctuation in the label.

| `i mod 4` | Label | Initial field |
| --- | --- | --- |
| 0 | `Plate` | Multiply `(((seed + i) mod 9) - 4)` by 125000 millionths. Format as a fixed six-place decimal. |
| 1 | `Rail, Ø` | Explicit JSON null |
| 2 | `Clip` | Omit the `on_hand` key completely |
| 3 | `Guide` | `"0.000000"` |

## Snapshot, then patch

Return original `rows` of part records, original `jobs`, and `pages`. Leave those arrays unchanged after applying a patch. Compute `before` from the original rows and `after` from a separate working state. Both summaries have these exact integer fields.

- `known_micro` sums all supplied nonnull amounts in millionths, including negative values.
- `nulls` counts explicit nulls. `absent` counts missing keys. Each makes its job `unknown`.
- `covered` counts known stock at least equal to the job's whole-unit requirement. `short` counts known stock below it. `unknown` counts indeterminate jobs. These three counts sum to `count`.

With no patch, use `status = snapshot`. For an unequal `base` and original revision, use `stale`, preserving the original summary and revision. Otherwise replace or create `on_hand` on the named existing part and increment the revision once. Use `applied`. Return `final_revision` in every case. Reject an unknown part for an applicable patch. A stale update must leave the snapshot intact.

## Hand check and benchmark discipline

Seed 1 with five rows yields -375000, null, absent, 0 and 125000 millionths. Their known sum is -250000. Supplying exactly three units for part 0002 makes its three-unit job covered and increases the known sum to 2750000. Compare individual rows as well as totals.

A later timed comparison should report preparation, encoding, decoding, reconstruction and end-to-end separately. Compare identical work and verify the decoded result outside the timing loop. Record hardware, versions, payload framing, warm-up, run counts, median, p95, raw byte counts and failures. Include a workload where the preferred implementation loses. The six small examples are correctness checks and cannot establish speed or size advantages.

## Command-line contract and verification

Read the single directory argument in [the example command](README.md#try-five-parts). It may be an absolute path containing spaces. Use only the files in that directory. Preserve the inputs. The directory name has no domain meaning. Emit exactly one UTF-8 JSON object on stdout. Send human diagnostics to stderr. Expected business findings and documented invalid packets produce their specified JSON with exit code zero. Unknown file, shape or runtime failures outside this profile should return a nonzero exit and a useful diagnostic.

`python verify.py` checks readability, including paired files, CSV shape and duplicate JSON keys. `python verify.py --run python app.py` runs the implementation separately on fresh copies of all 6 input sets. Object key order is immaterial. Field presence, values, JSON types and array order must agree. The harness checks input preservation. The 30-second per-example allowance applies only to this tiny acceptance suite.

The [boundary tests](tests/test_conformance.py) change only page size from two to three. Flattened rows, jobs and totals must agree while boundaries move. A stale patch cannot alter the stored revision or counts.

The [examples](examples/) and [expected answers](expected/) cover selected cases. They do not establish full correctness or business approval. Document the assumptions behind any extension.
