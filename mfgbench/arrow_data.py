"""Fixed-schema Arrow integration JSON profile and an optional PyArrow IPC stream."""

from itertools import accumulate

from .audit import require_equal
from .jsonio import shape, integer

FIELDS = (
    ("part", "utf8"),
    ("label", "utf8"),
    ("job", "utf8"),
    ("required", "int"),
    ("has_on_hand", "bool"),
    ("on_hand", "utf8"),
)


def _schema():
    return {
        "fields": [
            dict(
                name=k,
                nullable=k == "on_hand",
                children=[],
                type=dict(name=t, bitWidth=32, isSigned=False) if t == "int" else dict(name=t),
            )
            for k, t in FIELDS
        ]
    }


def _cells(rows):
    return [[row[k] for row in rows] for k, _ in FIELDS[:4]] + [
        ["on_hand" in row for row in rows],
        [row.get("on_hand") for row in rows],
    ]


def _rows(arrays):
    output = []
    for part, label, job, required, present, value in zip(*arrays, strict=True):
        if not present and value is not None:
            raise ValueError("absent quantity has a value")
        row = dict(part=part, label=label, job=job, required=required)
        if present:
            row["on_hand"] = value
        output.append(row)
    return output


def _offsets(values):
    return list(accumulate((len(s.encode()) for s in values), initial=0))


def integration(rows):
    """Produce one uncompressed integration-test record batch, including empty batches."""
    columns = []
    for (key, kind), values in zip(FIELDS, _cells(rows), strict=True):
        column = dict(name=key, count=len(rows), VALIDITY=[int(v is not None) for v in values])
        if kind == "utf8":
            values = [v if v is not None else "" for v in values]
            column["OFFSET"] = _offsets(values)
        if kind == "bool":
            values = [int(v) for v in values]
        column["DATA"] = values
        columns.append(column)
    return dict(schema=_schema(), batches=[dict(count=len(rows), columns=columns)])


def from_integration(document):
    shape(document, "schema batches", "Arrow integration file")
    require_equal(_schema(), document["schema"])
    require_equal(1, len(document["batches"]))
    batch = document["batches"][0]
    shape(batch, "count columns", "record batch")
    count = integer(batch["count"], "batch length")
    arrays = []
    for (key, kind), column in zip(FIELDS, batch["columns"], strict=True):
        fields = "name count VALIDITY DATA" + (" OFFSET" if kind == "utf8" else "")
        shape(column, fields, "column")
        require_equal(key, column["name"])
        require_equal(count, column["count"])
        data, valid = column["DATA"], column["VALIDITY"]
        if (
            type(data) is not list
            or type(valid) is not list
            or len(data) != count
            or len(valid) != count
        ):
            raise ValueError("misaligned buffers")
        if kind == "utf8":
            if not all(type(v) is str for v in data):
                raise ValueError("expected UTF-8 text")
            require_equal(_offsets(data), column["OFFSET"])
        cells = []
        for bit, value in zip(valid, data):
            integer(bit, "validity", 0, 1)
            if not bit:
                if key != "on_hand" or value != "":
                    raise ValueError("invalid null slot")
                value = None
            elif kind == "bool":
                value = bool(integer(value, "boolean", 0, 1))
            elif kind == "int":
                integer(value, key, 1, 2**32 - 1)
            elif key == "on_hand" and value == "":
                raise ValueError("empty amount")
            cells.append(value)
        arrays.append(cells)
    return _rows(arrays)


class ArrowIPC:
    """Optional connector. No implicit fallback or package installation."""

    def __init__(self):
        try:
            import pyarrow
        except ImportError as error:
            raise ValueError("Arrow IPC needs an existing PyArrow installation") from error
        self.pa = pyarrow
        types = {"utf8": pyarrow.string(), "int": pyarrow.uint32(), "bool": pyarrow.bool_()}
        self.schema = pyarrow.schema(
            [pyarrow.field(k, types[t], nullable=k == "on_hand") for k, t in FIELDS]
        )

    def encode(self, rows):
        arrays = [
            self.pa.array(v, type=f.type) for f, v in zip(self.schema, _cells(rows), strict=True)
        ]
        batch = self.pa.RecordBatch.from_arrays(arrays, schema=self.schema)
        output = self.pa.BufferOutputStream()
        with self.pa.ipc.new_stream(output, self.schema) as writer:
            writer.write_batch(batch)
        return output.getvalue().to_pybytes()

    def decode(self, raw):
        source = self.pa.BufferReader(raw)
        with self.pa.ipc.open_stream(source) as stream:
            if not stream.schema.equals(self.schema, check_metadata=True):
                raise ValueError("different Arrow schema")
            batches = list(stream)
        if len(batches) != 1 or source.tell() != len(raw):
            raise ValueError("expected one complete Arrow record batch")
        batch = batches[0]
        batch.validate(full=True)
        if any(c.null_count for c in batch.columns[:5]):
            raise ValueError("unexpected null in a required column")
        return _rows([col.to_pylist() for col in batch.columns])
