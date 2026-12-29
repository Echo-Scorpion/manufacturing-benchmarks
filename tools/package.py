"""Build a deterministic allowlisted ZIP and pure Python wheel using the standard library."""

import argparse
import base64
import csv
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import tomllib
from zipfile import ZipFile, ZipInfo, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
META = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
NAME = META["name"]
VERSION = META["version"]
DIST = f"{NAME}-{VERSION}"
INFO = DIST + ".dist-info"
V1 = (
    "01-update-null",
    "02-stale-update",
    "03-missing-field",
    "04-seed-and-boundary",
    "05-empty",
    "06-equal-to-need",
)
MODULES = """__init__ __main__ adapters arrivals arrow_data audit bench browser checks components
             documents drawings environment evidence families gate inventory jsonio ledger
             presentation replay scale stats store story timing view wire""".split()
PACKETS = ("documents", "factory-1", "families", "stock-history-017", "stream", "twins")
PORTS = ("inventory.mts", "scale.mjs", "handoff.mjs", "arrow.mjs")
ASSETS = ("app.mjs", "index.html", "probe.cjs", "reader.mjs", "report.mjs", "style.css")
TESTS = """arrow audit bench cli components conformance delivery documents extensions families
          inventory ledger package presentation profiles properties replay review scale story timing wire""".split()
GUIDES = ("METHOD.md", "RECIPES.md", "ADAPTERS.md", "REPRODUCE.md", "PROVENANCE.md", "RELEASE.md")
LICENSE_FILES = ("LICENSE", "NOTICE")


def _contents(path):
    src = ROOT / path
    if not src.resolve(strict=True).is_relative_to(ROOT) or src.is_symlink() or not src.is_file():
        raise ValueError("expected a project file " + path)
    return src.read_bytes()


def manifest():
    """No workspace traversal, even in a directory containing a private export."""
    return sorted(
        [
            *LICENSE_FILES,
            "CONTRIBUTING.md",
            "SECURITY.md",
            "README.md",
            "SPEC.md",
            "verify.py",
            "app.py",
            "pyproject.toml",
            "tools/package.py",
            "tools/ci.py",
            "tools/check_controls.py",
            "tools/qualification.py",
            "tools/review.py",
            "tests/__init__.py",
            "tests/test_observer.mjs",
            *("docs/" + f for f in GUIDES),
            *("tests/test_" + f + ".py" for f in TESTS),
            *("mfgbench/" + f + ".py" for f in MODULES),
            *("mfgbench/cases/" + f + ".json" for f in PACKETS),
            *("mfgbench/web/" + f for f in ASSETS),
            *("ports/" + f for f in PORTS),
            *("examples/" + f + "/input.json" for f in V1),
            *("expected/" + f + ".json" for f in V1),
        ]
    )


def _archive(contents):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as z:
        for filename, contents_bytes in sorted(contents.items()):
            meta = ZipInfo(filename, date_time=(2020, 1, 1, 0, 0, 0))
            meta.create_system = 3
            meta.external_attr = 0o100644 << 16
            z.writestr(meta, contents_bytes)
    return buffer.getvalue()


def _wheel(files):
    if tuple(META["license-files"]) != LICENSE_FILES:
        raise ValueError("project license files and distribution manifest differ")
    selected = {name: blob for name, blob in files.items() if name.startswith("mfgbench/")}
    for prefix in ("examples/", "expected/", "ports/"):
        selected.update(
            {"mfgbench/" + name: blob for name, blob in files.items() if name.startswith(prefix)}
        )
    for name in LICENSE_FILES:
        selected[f"{INFO}/licenses/{name}"] = files[name]
    headers = [
        "Metadata-Version: 2.4",
        f"Name: {NAME}",
        f"Version: {VERSION}",
        f"Summary: {META['description']}",
        f"Requires-Python: {META['requires-python']}",
        f"Author: {META['authors'][0]['name']}",
        f"License-Expression: {META['license']}",
        *(f"License-File: {name}" for name in LICENSE_FILES),
        *(f"Project-URL: {label}, {url}" for label, url in META["urls"].items()),
        "Keywords: " + ",".join(META["keywords"]),
        "Description-Content-Type: text/markdown",
    ]
    selected[INFO + "/METADATA"] = ("\n".join(headers) + "\n\n").encode() + files[META["readme"]]
    selected[INFO + "/WHEEL"] = (
        b"Wheel-Version: 1.0\nGenerator: mfgbench\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    selected[INFO + "/entry_points.txt"] = (
        "[console_scripts]\n" + "".join(f"{k} = {v}\n" for k, v in META["scripts"].items())
    ).encode()
    buf = StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for name, content in sorted(selected.items()):
        code = base64.urlsafe_b64encode(sha256(content).digest()).decode().rstrip("=")
        writer.writerow([name, "sha256=" + code, len(content)])
    writer.writerow([INFO + "/RECORD", "", ""])
    selected[INFO + "/RECORD"] = buf.getvalue().encode()
    return _archive(selected)


def _material():
    names = manifest()
    if len(names) != len(set(names)):
        raise ValueError("duplicate package entry")
    return {p: _contents(p) for p in names}


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    """PEP 517 entry point. Wheel building needs no compiler, downloads or private inputs."""
    name = DIST + "-py3-none-any.whl"
    content = _wheel(_material())
    with (Path(wheel_directory) / name).open("xb") as f:
        f.write(content)
    return name


def build(destination):
    files = _material()
    wheel = _wheel(files)
    sums = "".join(f"{sha256(b).hexdigest()}  {p}\n" for p, b in sorted(files.items()))
    source = _archive(
        {DIST + "/" + k: v for k, v in {**files, "SHA256SUMS": sums.encode()}.items()}
    )
    dest = Path(destination)
    paths = dest / (DIST + ".zip"), dest / (DIST + "-py3-none-any.whl")
    dest.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in paths):
        raise FileExistsError("choose a fresh destination")
    for path, blob in zip(paths, (source, wheel)):
        with path.open("xb") as stream:
            stream.write(blob)
    return paths


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, default=Path("dist"))
    for file in build(args.parse_args().out):
        print(sha256(file.read_bytes()).hexdigest(), file.name)
