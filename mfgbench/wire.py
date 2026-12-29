"""Transport adapters. Everything needed for the JSON and column controls ships with Python."""

from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
from importlib.machinery import PathFinder
from importlib.util import module_from_spec
from importlib.machinery import ExtensionFileLoader
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

from .arrow_data import ArrowIPC, integration, from_integration
from .audit import require_equal
from .jsonio import encode, integer, load_json, shape

NAMES = ("part", "label", "job", "required", "on_hand")
CONTROLS = ("json", "json+gzip", "columns", "columns+gzip")
FORMATS = ("json", "columns", "serde", "serde-native", "arrow-json", "arrow")


def split_name(name):
    kind, plus, coding = name.partition("+")
    if kind not in FORMATS or (plus and coding not in ("gzip", "ccpack")):
        raise ValueError(f"use {', '.join(FORMATS)} with optional +gzip or +ccpack")
    return kind, coding


def receipt(name, raw, payload, *, capture=False):
    """Bind a timed result to its actual bytes after the clock has stopped."""
    return dict(
        adapter=name,
        serialized_sha256=sha256(raw).hexdigest(),
        payload_sha256=sha256(payload).hexdigest(),
        gzip_b64=b64encode(payload).decode("ascii") if capture and name.endswith("+gzip") else None,
    )


def verify_receipts(name, observations, frame):
    """Recreate built-in serialized bytes and check the sender's actual gzip member.

    A receiver may run a different zlib build. Reading the original member is
    portable, while recompressing the message can legitimately change its bytes.
    """
    kind, _, coding = name.partition("+")
    first = observations[0]
    sizes = first.get("bytes", first)
    raw_len = integer(sizes["serialized"], "serialized", 1)
    payload_len = integer(sizes["payload"], "payload", 1)
    reference = first.get("receipt")
    shape(reference, "adapter serialized_sha256 payload_sha256 gzip_b64", "wire receipt")
    if kind in ("json", "columns", "arrow-json"):
        raw = Wire(kind).serialize(frame)
        require_equal(len(raw), raw_len, "$.serialized")
        require_equal(
            sha256(raw).hexdigest(), reference["serialized_sha256"], "$.serialized_sha256"
        )
    if coding == "gzip":
        encoded = reference["gzip_b64"]
        if type(encoded) is not str or not encoded:
            raise ValueError("missing gzip witness")
        try:
            packed = b64decode(encoded, validate=True)
            inflater = zlib.decompressobj(zlib.MAX_WBITS + 16)
            clear = inflater.decompress(packed, raw_len + 1)
        except (ValueError, zlib.error, OverflowError) as exc:
            raise ValueError("invalid gzip witness") from exc
        if (
            not inflater.eof
            or inflater.unused_data
            or len(clear) != raw_len
            or len(packed) != payload_len
        ):
            raise ValueError("incorrect gzip member or lengths")
        require_equal(receipt(name, clear, packed, capture=True), reference, "$.gzip")
    else:
        require_equal(None, reference["gzip_b64"])
        if not coding and not name.startswith("custom/"):
            require_equal(raw_len, payload_len, "$.payload")
            require_equal(reference["serialized_sha256"], reference["payload_sha256"])
    for i, row in enumerate(observations):
        seen = row.get("receipt")
        shape(seen, "adapter serialized_sha256 payload_sha256 gzip_b64", "wire receipt")
        require_equal(name, seen["adapter"], "$.adapter")
        if i:
            require_equal(None, seen["gzip_b64"])
        for key in ("serialized_sha256", "payload_sha256"):
            value = seen[key]
            if type(value) is not str or len(value) != 64 or len(bytes.fromhex(value)) != 32:
                raise ValueError("invalid wire digest")
            if not name.startswith("custom/"):
                require_equal(reference[key], value, "$." + key)


def columns(rows):
    cells = [[row[k] for row in rows] for k in NAMES[:4]]
    return cells + [["on_hand" in row for row in rows], [row.get("on_hand") for row in rows]]


def reassemble(cells):
    if type(cells) is not list or len(cells) != 6 or any(type(col) is not list for col in cells):
        raise ValueError("expected six columns")
    rows = []
    for part, label, job, required, present, value in zip(*cells, strict=True):
        if type(present) is not bool or (not present and value is not None):
            raise ValueError("incorrect presence metadata")
        row = dict(part=part, label=label, job=job, required=required)
        if present:
            row["on_hand"] = value
        rows.append(row)
    return rows


def _trusted_module(name, path, *, extension=False):
    """Load only the caller's selected package, without installation or bytecode writes."""
    spec = PathFinder.find_spec(name, [str(path)])
    if not spec or not spec.loader:
        raise ValueError(f"selected artifact has no compatible {name} for this interpreter")
    if name in sys.modules:
        module = sys.modules[name]
        if module.__spec__.origin != spec.origin:
            raise ValueError("start a new process to compare a different wheel")
    else:
        module = module_from_spec(spec)
        sys.modules[name] = module
        previous = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(name, None)
            raise
        finally:
            sys.dont_write_bytecode = previous
    if extension:
        native = sys.modules.get(name + "." + name, module)
        if not isinstance(native.__spec__.loader, ExtensionFileLoader) or not Path(
            native.__file__
        ).resolve().is_relative_to(path):
            raise ValueError("expected the native extension from the selected directory")
        return native
    return module


def _codec(path, backend):
    module = _trusted_module("custom_serializer", path)
    required = module.Mode.REQUIRED
    fields = tuple(module.Field(i, module.Kind.TEXT, required, 128) for i in range(1, 4))
    fields += (
        module.Field(4, module.Kind.U32, required),
        module.Field(5, module.Kind.TEXT, module.Mode.OPTIONAL, 64),
    )
    schema = module.Schema(213, 1, fields)
    result = module.NamedCodec(module.encode(schema, []), NAMES, backend=backend)
    if result.backend != backend:
        raise ValueError("selected backend did not activate")
    return result


def external(executable, operation, data, *params):
    """Include process creation and file exchange in all external codec timings."""
    with TemporaryDirectory(prefix="codec ") as tmp:
        src, dst = Path(tmp) / "input.bin", Path(tmp) / "output.bin"
        src.write_bytes(data)
        result = subprocess.run(
            [str(executable), operation, src.name, dst.name, *params],
            cwd=tmp,
            timeout=60,
            capture_output=True,
        )
        if result.returncode:
            raise ValueError(f"ccpack {operation} failed with exit {result.returncode}")
        return dst.read_bytes()


def artifact(path, option):
    if path is None:
        raise ValueError(f"provide a trusted local artifact with {option}")
    p = Path(path).resolve(strict=True)
    if not p.is_file():
        raise ValueError(f"{option} must be a file")
    return p


class Wire:
    """One logical message, reversible serialization, then optional compression."""

    def __init__(self, name="json", *, serializer_wheel=None, ccpack=None, native_site=None):
        self.name = name
        self.kind, self.compression = split_name(name)
        self.artifacts = {}
        if self.kind == "arrow":
            self.portable = ArrowIPC()
        if self.kind in ("serde", "serde-native"):
            path = artifact(serializer_wheel, "--serializer-wheel")
            self.artifacts["portable_wheel"] = sha256(path.read_bytes()).hexdigest()
            if self.kind == "serde-native":
                if not native_site or not Path(native_site).is_dir():
                    raise ValueError("provide a trusted extension directory with --native-site")
                extension = _trusted_module(
                    "_custom_serializer_native", Path(native_site).resolve(), extension=True
                )
                self.artifacts["native_extension"] = sha256(
                    Path(extension.__file__).read_bytes()
                ).hexdigest()
            self.portable = _codec(path, "native" if self.kind == "serde-native" else "portable")
        if self.compression == "ccpack":
            self.external = artifact(ccpack, "--ccpack")
            self.artifacts["ccpack"] = sha256(self.external.read_bytes()).hexdigest()

    def serialize(self, frame):
        if self.kind == "json":
            return encode(frame)
        header = frame.copy()
        rows = header.pop("rows")
        if self.kind == "columns":
            return encode([header, columns(rows)])
        if self.kind == "arrow-json":
            return encode([header, integration(rows)])
        meta = encode(header)
        return len(meta).to_bytes(4, "big") + meta + bytes(self.portable.encode(rows))

    def decode(self, raw):
        if self.kind == "json":
            return load_json(raw)
        if self.kind in ("columns", "arrow-json"):
            header, cells = load_json(raw)
            rows = reassemble(cells) if self.kind == "columns" else from_integration(cells)
        else:
            n = 4 + int.from_bytes(raw[:4], "big")
            if len(raw) <= n:
                raise ValueError("truncated portable frame")
            header = load_json(raw[4:n])
            rows = self.portable.decode(raw[n:])
        shape(header, "owner revision total tag kind base", "metadata")
        return dict(header, rows=rows)

    def compress(self, raw):
        if self.compression == "gzip":
            return gzip.compress(raw, compresslevel=6, mtime=0)
        if self.compression == "ccpack":
            return sha256(raw).digest() + external(self.external, "encode", raw)
        return raw

    def decompress(self, payload):
        if self.compression == "gzip":
            return gzip.decompress(payload)
        if self.compression == "ccpack":
            if len(payload) < 33:
                raise ValueError("truncated compressed frame")
            return external(self.external, "decode", payload[32:], "--expect", payload[:32].hex())
        return payload

    def pack(self, frame):
        return self.compress(self.serialize(frame))

    def restore(self, payload):
        return self.decode(self.decompress(payload))

    def __call__(self, frame):
        return self.restore(self.pack(frame))
