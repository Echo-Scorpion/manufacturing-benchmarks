# Connecting another implementation

The public boundaries are ordinary UTF-8 JSON and documented command lines. Use a dedicated directory for fictional data. Pass only trusted code when selecting a local executable or library. The suite never installs an adapter, sends data to a remote service or imports code named in a data file. The [provenance guide](PROVENANCE.md) describes optional integrations and their distribution boundaries.

## Consume the ERP packet

```sh
python -m mfgbench handoff work/packet
node ports/handoff.mjs work/packet > work/observed.json
python -m mfgbench grade work/observed.json
```

Use a shell that redirects UTF-8 bytes. On Windows with legacy PowerShell, use the provided Python CI command or run the Node consumer from a terminal that preserves its stdout bytes. A pass returns `benchmark_allowed=true` with ten checked events. For a third-party baseline pass `--reference work/baseline.json`. The baseline is checked first. A wrong baseline disqualifies both sides.

| File | Reader contract |
| --- | --- |
| recipe.json | Fixture parameters and ordered control points |
| wire.json | Eight captured messages, including a late callback challenged after revocation |
| arrow.json | Standalone Arrow integration JSON profile of the first 500 rows. Read with `node ports/arrow.mjs work/packet/arrow.json`. |
| events.json | Chronological message indices, observed durable effects and command statuses. Indices are zero-based. A null index means no data reply. |
| expected.json | Exact ten-state answer key. Withhold it from the reader and supply only its observed states to the grader. |

The first seven frames provide the delivered page messages. The eighth represents a previously captured callback to test after revocation. Never request new rows for a revoked scope. The observer checks the identity, revision and tag before publishing the immutable result. The server reports a committed effect at the interrupted checkpoint. A browser without the reply must show a pending result until the receipt is recovered. Each subsequent accepted observation must be bound to the active request generation.

A message contains owner, revision, total, tag, kind, base and rows. Owner contains scope, stream, query, page, size and generation. The stable page identity is the ordered array `[scope,stream,query,page,size]`. The tag is lowercase SHA-256 over compact UTF-8 JSON of `[identity,revision,total,full_rows]`. Sort object keys recursively and keep arrays in their original order. Use literal Unicode and integer numbers. This fixture has ASCII keys. Generation determines ownership and is intentionally outside the reusable tag.

- A **page** has a null base and all requested rows.
- A **confirmed** response repeats the exact cached tag and revision. Its rows are empty.
- A **delta** has the base tag, next revision and one full replacement row for an existing part on this page. Rebuild in place by part identity. Validate the tag of the whole reconstructed result. A missing base, truncated result or revision gap calls for a fresh page.

Send part, label, job, required and optionally on_hand. Never coerce a missing quantity to null or zero. The client independently computes the decision. The report checks the resulting row, page and decision at every checkpoint. A problem at the second checkpoint could read `event=confirmed`, `path=$[1].rows[2].on_hand`, `reason=unexpected`, `expected=<absent>`, `actual=null`. Array offsets in a discrepancy are zero-based. The count of checked checkpoints is one-based. Failed comparisons exit nonzero and write the discrepancy in place of a ranking to a new requested output file.

## Built-in transports

| Option | Representation |
| --- | --- |
| json | Ordinary JSON envelope including rows |
| columns | JSON array containing header and six parallel vectors for part, label, job, required, has_on_hand and on_hand |
| arrow-json | JSON header plus a single Arrow integration-test JSON batch. UTF-8 byte offsets, field types, validity and the additional presence column are explicit. |
| arrow | Optional PyArrow stream with the same six columns and one record batch. Prefix the compact JSON header with its four-byte big-endian length. Requires an already available PyArrow runtime. |
| serde | Explicitly supplied portable serializer wheel, same header framing as arrow and a schema-bound named row frame |
| serde-native | Same portable API plus an explicitly supplied Rust-backed extension. Backend selection is checked. |

A required presence bit is false only for a missing field. Values for both null and absent have invalid quantity slots. The presence vector must never be discarded. In the typed batches, part, label, job and on_hand are UTF-8, required is unsigned 32-bit and has_on_hand is boolean. Only on_hand is nullable. Arrow integration JSON checks buffer semantics. It has substantial diagnostic overhead. Its results do not describe binary IPC performance.

Append `+gzip` to compress a message at level 6 with mtime zero. Append `+ccpack` to invoke a separately supplied local CLI with `encode INPUT OUTPUT` and `decode INPUT OUTPUT --expect SHA256_HEX` via temporary files. That profile prefixes the compressed payload with 32 bytes of SHA-256 for exact restoration. Its modeled cost includes the checksum, process launch and file I/O. It makes no claim about in-process codec throughput.

The optional serializer schema is 213, revision 1. Field numbers 1–3 are required text up to 128 bytes in part, label and job order. Field 4 is a required unsigned 32-bit requirement. Field 5 is optional text up to 64 bytes with distinct absence and null. Use the same wheel in both arms and an interpreter matching the native extension ABI. No optional artifacts are redistributed. For byte-compatible implementations the following is stronger than an ordinary semantic comparison.

```sh
python -m mfgbench interop --serializer-wheel local/serializer.whl --native-site local/native --output work/interop.json
python -m mfgbench audit work/interop.json
```

Use only local copies you are authorized to execute. Replace the relative example locations with your own. The portable and native encoders must produce identical bytes, and both readers must decode the other encoder's output. A different encoding can still use `compare` without claiming byte compatibility.

## Bring a local adapter

Implement four functions, or just serialize and decode if there is no compression. A codec receives the complete envelope as a Python dictionary. Serialize and compress return bytes. Decode returns a complete dictionary. Use exact text and integers, preserve input and leave ownership, job decisions and receipts to the harness. An exception aborts the comparison. The following example is a complete standalone Python file. Run it with this directory on the import path or the wheel installed.

```python
import gzip
from mfgbench.adapters import CustomWire
from mfgbench.bench import compare_wires
from mfgbench.evidence import save, seal
from mfgbench.jsonio import encode, load_json
from mfgbench.wire import Wire

level_one = CustomWire(
    "gzip.level1", source=__file__, serialize=encode, decode=load_json,
    compress=lambda data: gzip.compress(data, compresslevel=1, mtime=0),
    decompress=gzip.decompress,
)
trial = compare_wires(Wire("json+gzip"), level_one, events=["fresh", "delta"])
save("work/levels.json", seal(trial))
```

Use a stable identifier and retain the exact adapter source matching the recorded fingerprint. For an external database, materialize the same chronological observations as JSON. No in-process plugin is necessary.

## Bring a workload

A small fixture can supply a reviewed sequence of named events. Keep the observed output separate. A first hand check could use these two files.

**fixture.json**

```json
{"version":1,"id":"transfer-9","input":[["send",2],["receive",1]],"expected":[
  {"event":"send","source":3,"transit":2,"destination":0},
  {"event":"receive","source":3,"transit":1,"destination":1}]}
```

**observed.json**

```json
[{"event":"send","source":3,"transit":2,"destination":0},
 {"event":"receive","source":3,"transit":1,"destination":1}]
```

The source started at five pieces. A partial receipt leaves one in transit. Replacing that transit balance with zero fails at the second event. Run `python -m mfgbench grade observed.json --fixture fixture.json`. This verdict applies to the declared fixture alone. An outside team owns its rules, adapter, input provenance and truth review. Custom observations never replace the suite's answer keys.
