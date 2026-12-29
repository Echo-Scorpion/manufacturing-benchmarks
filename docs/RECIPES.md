# Workloads and answer keys

Every identifier, movement, quantity and drawing here is fictional. No clock, locale, database export, private price list or runtime random generator supplies a public record. Packet order is meaningful. Identifiers are Unicode strings with no case folding or normalization. Sum and compare counts as integers. A millionth is exactly 0.000001 of one unit.

## Inventory v1

[The original specification](../SPEC.md) and [the six frozen pairs](../examples/) define the adapter. Keep this recipe at four-digit IDs, no more than 9,999 parts and one optional patch. Do not let scale scenarios change old answers.

For seed 1 and five parts, stock starts at −375,000 millionths, null, absent, zero and 125,000 millionths. Giving part 0002 three units covers J0002. The known sum becomes 2,750,000. Giving a previously absent part an explicit zero instead removes one unknown and creates one shortage. It cannot cover a positive requirement. A stale patch leaves all values, identities and revision unchanged.

For [the equal-total challenge](../mfgbench/cases/twins.json), use six rows and receive three units against either 0002 or 0006. The original arrays remain identical. Both reports have one covered job, three shortages and two unknowns. Check the exact covered job in the supplemental evidence. A transport that swaps the two parts can pass every summary check.

## Inventory delivery and recovery

[The 500-row recipe](../mfgbench/cases/stream.json) specifies the complete expected order. The 1,000 v1 rows at revision 10 produce two pages. Join each part with its job and requirement. Expose a decision on every rendered row. Page one initially contains 125 explicit nulls, 125 absent quantities and 250 known shortages. At revision 11, one null becomes 3.000000, only J0002 becomes covered, 124 nulls and 125 absent values remain. Page two starts with part 0501.

| Checkpoint | Visible result |
| --- | --- |
| Fresh, confirm, turn | Page one at revision 10, same confirmed page with no replacement rows, then page two at 10 |
| Return | Request 4 remains in flight while request 5 owns the new page one |
| Interrupted | The server commits the receipt and loses the reply. The last confirmed page stays at 10 with a visible pending state. The server observes one effect. The client does not yet know that count. |
| Recovered | Reopen the database and retry the identical command. A payload-bound receipt returns revision 11 with one effect. Apply the one-row change only to the exact cached base. |
| Late, stale | Discard request 4. Reject a second command based on revision 10. Neither may change the active page. |
| Reopened, revoked | A new reader recovers the entire page at 11. Revocation clears visible and cached rows. A delayed callback cannot restore them. |

The comparison uses two distinct sources of truth. A small table defines the transitions and a seed-one lookup computes every expected row directly from the part number. SQLite stores the projection, signed decimal text and explicit presence bit. Its transaction updates stock, revision and receipt together. The JavaScript observer reconstructs page ownership, typed quantities and decisions from messages alone. The browser does a separate full-state check before display.

## Factory-1 scale stream

[The frozen manifest](../mfgbench/cases/factory-1.json) was cross-checked with independent Python and JavaScript producers. It is a regression reference for this exact recipe, alongside a separate hand-computed five-row example in the tests. A million initial rows, 100,000 events and a million resulting rows can be verified without keeping the inventory in RAM. Only changed keys and the current receipt are needed for this specific retry pattern.

| Parameter | Range | Default |
| --- | --- | --- |
| rows | 1–9,999,999 | 1,000,000 |
| events | 0–1,000,000 | 100,000 |
| page_size | 1–8,192 | 500 |
| seed | 0–65,535 | 1 |

For zero-based index `i`, pad `i+1` to seven decimal digits. Job ID is J followed by the part ID. Set required units to `1 + (seed + i) mod 5`. Cycle labels in the exact order `Plate`, `Rail, Ø`, `Clip`, `Guide`, `Équerre`, `Cafe\u0301`, `板`. The sixth uses e followed by combining acute accent. With `i mod 10` equal to 1, 2 or 3 use null, missing or explicit zero respectively. Otherwise use `(((seed + 17*i) mod 97) - 21) * 125000` millionths. Compare with a million times the required units and return covered, short or unknown as in v1.

Start at revision 10. For each one-based event number `t` use these rules in priority order.

1. Every tenth event retries event `t-2` with its exact command ID, original base, part and quantity. Return recovered without a second effect.
2. Other events use command ID `t`. If divisible by 5 the zero-based part index is `(seed + 104729 * floor(t/5)) mod rows`. Otherwise use `(seed + 31*t) mod min(64, rows)`. This concentrates changes on a small hot set.
3. Request `(((seed + 7*t) mod 25) - 6) * 250001` millionths. On events ending in 9 supply current revision minus one. Return stale with the existing row unchanged. All other commands use the current revision, replace stock and advance once.
4. Emit the resulting row even on stale or recovered requests. The default history has 80,000 applications, 10,000 rejections, 10,000 recoveries and final revision 80,010.

Use compact UTF-8 JSON, no ASCII escaping of non-ASCII labels, no whitespace, and a single LF after **every** record. For the three stream fingerprints only, field ordering is part of the byte format. Other JSON object comparisons ignore key order.

- `initial.ndjson` and `final.ndjson` contain `[1 + floor(i/page_size), row]` in generation order. Insert fields as `part, job, label, required, on_hand, decision`. Omit the on_hand member entirely when missing.
- `events.ndjson` contains `[command, base, part, amount, status, resulting_revision, resulting_row]`.
- Compute SHA-256 over each exact stream including its final LF. Count bytes and records separately. An empty event stream has zero bytes.
- The component profile `mixed` uses the initial records only. The `serial` variation appends a space and the first 32 lowercase hex digits of SHA-256 over UTF-8 `serial/1:{seed}:{i}` to each label. Neither sends the derived decision. Compute it again on receipt.

## Business workloads

[The literal case recipes](../mfgbench/cases/families.json) use small lists so a second team can calculate the answers without importing code. All positions, slots, days and queue orders are fixed inputs. Whole pieces, whole minutes and millimetres are exact in these cases.

| Case | Rule and discriminating answer |
| --- | --- |
| stock-history | Transfer from A through transit T to B. A null endpoint means external stock. Apply each movement ID once. A duplicate must have identical intent. Keep negative balances. After partial receipts and an issue, the ending A, T, B balances are 1, 0, 1. |
| bom-revisions | For each assembly independently choose the latest start day at or before the order day. Multiply integer factors along every path and add leaves. A known assembly without an active revision is an error. Day 8 switches pair content. Day 10 also changes the kit itself. |
| skewed-demand | Subtract held stock first and clamp usable stock to zero. Allocate in queue order, allowing partial supply. Jobs a and b receive 2 and 3 of the 5 available pieces of P. Later requests for P receive zero. |
| slot-lineage | Compare the included and installed part and quantity by required slot. Preserve leading zeros. Return only mismatched slots in lexical order. An unchanged total is insufficient. |
| kit-handoff | Order enough packs to cover need, rounded up to an order multiple. Arrival and clearance are distinct. Events at the cutoff count. At minute 60 only 3 are cleared. Material first becomes usable at 61. Checked kits share one serial machine. Report start, idle time since previous finish and finish. |
| cut-list | A length is available after trim on both ends and one kerf between adjacent cuts. Each demand ID is required once. Return feasibility, signed remnant in mm, missing and excess IDs. A nonnegative remainder alone does not prove feasibility. |

[Late-posting ledger 017](../mfgbench/cases/stock-history-017.json) follows one part across ordered plant and bin pairs. Each posting is `[plant, document, effective_day, posting_sequence, bin, signed_pieces, reverses]`. The identity is plant plus document within this part history. Sequence increases strictly. A retry may change only the sequence. A reversal must exactly cancel a previous, unreversed original at the same location and effective day. An observation `[day, watermark]` includes both bounds. On day 2 west A shows 8 pieces at watermark 5, 10 at watermark 6 and 9 after the correction at watermark 8. East A retains its own receipt numbered 01. Direct replay and independent SQL also check distinct revisions of the BOM and the ordered demand allocation.

## Drawing revisions

[The hand check](../mfgbench/cases/documents.json) changes only the second page of a UTF-8 drawing. Read page 3 then page 2, recover the original and current bytes exactly and deny cross-scope access. Selection order and repetitions matter. A damaged requested page invalidates the whole selection.

For the larger drawing, generate 32 pages of 32,768 bytes by default. Truncate the following concatenations to the requested page size.

- On even zero-based page `i`, repeat UTF-8 `ID NNNN · Plate Ø 8\n` with the one-based page number padded to four digits.
- On odd pages concatenate the binary SHA-256 outputs for UTF-8 `drawing.1/{i}/{k}`, starting at block 0. This is a deterministic dense-byte control.
- On the third page replace the first ASCII 8 with 9 in revision two. Read the last, third and first pages in that order. Reconstruct both revisions completely.

Compare whole-revision objects and independently compressed pages with and without gzip level 6. Deduplicate identical contents within one document and access scope. Charge both manifests to storage and the requested manifest plus required distinct objects to a selective read. Byte costs model stored data and metadata, excluding filesystem allocation. Access latency is an in-memory operation. Digest checks demonstrate exact recovery, without claiming authentication or implementing production authorization.
