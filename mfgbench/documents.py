"""Immutable multi-page drawing revisions and verifiable, ordered selective access."""

import gzip
from hashlib import sha256
from pathlib import Path

from .audit import require_equal
from .jsonio import canonical, integer, load_json


def read_case():
    return load_json((Path(__file__).parent / "cases" / "documents.json").read_bytes())


def compress(data, codec):
    if codec == "gzip":
        return gzip.compress(data, compresslevel=6, mtime=0)
    if codec == "plain":
        return data
    raise ValueError("unsupported document codec")


class Archive:
    """One document and permission scope. A revision publishes its manifest last."""

    def __init__(self, document, scope, codec):
        if not document or not scope:
            raise ValueError("document and scope required")
        self.document, self.scope, self.codec = document, scope, codec
        self.objects = {}
        self._index = {}

    def revoke(self):
        self.scope = None

    def commit(self, revision, pages):
        if self.scope is None:
            raise PermissionError("scope revoked")
        if integer(revision, "revision", 1) != len(self._index) + 1:
            raise ValueError("out of sequence revision")
        if (
            not isinstance(pages, (list, tuple))
            or not pages
            or any(type(p) is not bytes for p in pages)
        ):
            raise ValueError("expected a list of pages as bytes")
        entries, pending = [], {}
        for page in pages:
            key = sha256(page).hexdigest()
            if key not in self.objects and key not in pending:
                pending[key] = compress(page, self.codec)
            entries.append((key, len(page)))
        self.objects.update(pending)
        self._index[revision] = tuple(entries)

    def manifest(self, scope, revision):
        if self.scope is None or self.scope != scope:
            raise PermissionError("access denied")
        return self._index[integer(revision, "revision", 1, len(self._index))]

    def fetch(self, scope, revision, selection=None):
        manifest = self.manifest(scope, revision)
        indexes = range(1, len(manifest) + 1) if selection is None else selection
        pages = []
        for index in indexes:
            key, length = manifest[integer(index, "page number", 1, len(manifest)) - 1]
            blob = self.objects.get(key)
            if blob is None:
                raise ValueError("missing document page")
            try:
                page = gzip.decompress(blob) if self.codec == "gzip" else blob
            except (OSError, EOFError) as error:
                raise ValueError("truncated or malformed document page") from error
            if len(page) != length or sha256(page).hexdigest() != key:
                raise ValueError("invalid document page")
            pages.append(page)
        return pages

    def metadata(self, scope, revision):
        return canonical(
            dict(
                document=self.document,
                scope=scope,
                codec=self.codec,
                revision=revision,
                pages=self.manifest(scope, revision),
            )
        )

    def stored_bytes(self):
        index = sum(len(self.metadata(self.scope, rev)) for rev in self._index)
        return dict(payload=sum(map(len, self.objects.values())), metadata=index)


def document_case(codec):
    case = read_case()
    key = case["scope"]
    doc = Archive(case["document"], key, codec)
    original = [p.encode() for p in case["pages"]]
    doc.commit(1, original)
    number, change = case["replace"]
    revised = original[:]
    revised[number - 1] = change.encode()
    doc.commit(2, revised)
    changes = [
        n for n, (a, b) in enumerate(zip(doc.manifest(key, 1), doc.manifest(key, 2)), 1) if a != b
    ]
    result = dict(
        changed=changes,
        previous=b"".join(doc.fetch(key, 1)).decode(),
        selected=[p.decode() for p in doc.fetch(key, 2, case["request"])],
        current=b"".join(doc.fetch(key, 2)).decode(),
    )
    require_equal(case["expected"], result, "$.drawing")
    return result


def render_pages(count=32, size=32768):
    """Even zero-based pages are repetitive. Odd pages approximate dense attachments."""
    integer(count, "page count", 3, 1024)
    integer(size, "page bytes", 32, 1_048_576)
    pages = []
    for i in range(count):
        if i % 2:
            blocks = (
                sha256(f"drawing.1/{i}/{k}".encode()).digest() for k in range((size + 31) // 32)
            )
            pages.append(b"".join(blocks)[:size])
        else:
            line = f"ID {i + 1:04d} · Plate Ø 8\n".encode()
            pages.append((line * (1 + size // len(line)))[:size])
    current = pages[:]
    current[2] = current[2].replace(b"8", b"9", 1)
    return pages, current
