"""Record the execution boundary without host, user or absolute path identifiers."""

import os
import platform
import sqlite3
import sys
import zlib
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from time import get_clock_info

from . import __version__

MODULE = Path(__file__).resolve().parent
ROOT = MODULE if (MODULE / "examples").is_dir() else MODULE.parent


def peak_rss():
    """Process high water mark in bytes. Includes interpreter, excludes child processes."""
    if sys.platform == "win32":
        import ctypes as c
        from ctypes import wintypes as w

        class Counters(c.Structure):
            _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [
                (name, c.c_size_t)
                for name in ("peak", "current", "pp", "p", "pnp", "np", "file", "pfile")
            ]

        info = Counters()
        info.cb = c.sizeof(info)
        fn = c.WinDLL("psapi").GetProcessMemoryInfo
        fn.argtypes = [w.HANDLE, c.POINTER(Counters), w.DWORD]
        if not fn(w.HANDLE(-1), c.byref(info), info.cb):
            raise c.WinError()
        return info.peak
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )


def ram():
    if sys.platform == "win32":
        import ctypes as c

        class Status(c.Structure):
            _fields_ = [("length", c.c_ulong), ("load", c.c_ulong)] + [
                (name, c.c_uint64)
                for name in (
                    "total",
                    "available",
                    "page",
                    "apage",
                    "virtual",
                    "avirtual",
                    "extended",
                )
            ]

        s = Status()
        s.length = c.sizeof(s)
        if not c.windll.kernel32.GlobalMemoryStatusEx(c.byref(s)):
            raise c.WinError()
        return s.total, s.available
    if sys.platform.startswith("linux"):
        data = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        return tuple(int(data[k].split()[0]) * 1024 for k in ("MemTotal", "MemAvailable"))
    return None, None


@lru_cache(maxsize=1)
def source_id():
    """Digest the executable distribution. Newline translation should not change its ID."""
    h = sha256()
    for base, prefix, pattern in (
        (MODULE, "mfgbench/", "*.py"),
        (MODULE, "mfgbench/", "cases/*.json"),
        (MODULE, "mfgbench/", "web/*.*"),
        (ROOT, "", "ports/*.m?s"),
        (ROOT, "", "examples/*/input.json"),
        (ROOT, "", "expected/*.json"),
    ):
        for p in sorted(base.glob(pattern)):
            if p.is_file():
                h.update((prefix + p.relative_to(base).as_posix()).encode() + b"\0")
                h.update(sha256(p.read_bytes().replace(b"\r\n", b"\n")).digest())
    return h.hexdigest()


def environment():
    total, available = ram()
    logical = os.cpu_count()
    allowed = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else logical
    system = platform.system()
    vm = system == "Linux" and "microsoft" in platform.release().lower()
    cpu = platform.processor()
    if system == "Linux" and Path("/proc/cpuinfo").is_file():
        cpu = next(
            (
                line.split(":", 1)[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            cpu,
        )
    return dict(
        suite=__version__,
        source=source_id(),
        system=system,
        release=platform.release(),
        recorded_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        pyarrow=getattr(sys.modules.get("pyarrow"), "__version__", None),
        machine_class="linux-wsl" if vm else system.lower(),
        arch=platform.machine(),
        cpu=cpu,
        logical_cpus=logical,
        allowed_cpus=allowed,
        ram_bytes=total,
        available_bytes_at_start=available,
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        zlib=zlib.ZLIB_RUNTIME_VERSION,
        timer_resolution_ns=round(get_clock_info("perf_counter").resolution * 1e9),
    )
