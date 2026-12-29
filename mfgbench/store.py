"""SQLite projection for fictional inventory. No customer tables or network clients."""

import sqlite3

from .inventory import generate, micro
from .jsonio import canonical, integer


class InventoryStore:
    """An ordered projection with a revision and an atomic, payload-bound receipt."""

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)

    def close(self):
        self.db.close()

    def seed(self, count=1000, seed=1):
        integer(count, "count", 0, 9999)
        integer(seed, "seed", 0, 8)
        rows, jobs = generate(seed, count)
        with self.db:
            self.db.execute("""CREATE TABLE stock(
                n INTEGER PRIMARY KEY, part TEXT UNIQUE, label TEXT,
                present INTEGER, amount TEXT, job TEXT, required INTEGER)""")
            self.db.execute("CREATE TABLE meta (revision INTEGER, total INTEGER)")
            self.db.execute("INSERT INTO meta VALUES (10, ?)", (count,))
            self.db.execute("""CREATE TABLE receipt(
                id TEXT PRIMARY KEY, payload BLOB, revision INTEGER)""")
            self.db.executemany(
                "INSERT INTO stock VALUES(?,?,?,?,?,?,?)",
                (
                    (
                        n,
                        row["part"],
                        row["label"],
                        int("on_hand" in row),
                        row.get("on_hand"),
                        job["job"],
                        job["required"],
                    )
                    for n, (row, job) in enumerate(zip(rows, jobs, strict=True))
                ),
            )

    def effects(self):
        return self.db.execute("SELECT COUNT(*) FROM receipt").fetchone()[0]

    def change(self, command, base, part, amount):
        integer(base, "base")
        if not isinstance(command, str) or not command or not isinstance(part, str):
            raise ValueError("command and part identities are required")
        micro(amount)
        payload = canonical([base, part, amount])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute(
                "SELECT payload, revision FROM receipt WHERE id=?", (command,)
            ).fetchone()
            if old:
                if old[0] != payload:
                    raise ValueError("receipt reused for different intent")
                return "recovered", old[1]
            current = self.db.execute("SELECT revision FROM meta").fetchone()[0]
            if base != current:
                return "stale", current
            if (
                self.db.execute(
                    "UPDATE stock SET present=1,amount=? WHERE part=?", (amount, part)
                ).rowcount
                != 1
            ):
                raise ValueError("unknown applicable part")
            self.db.execute("UPDATE meta SET revision=revision+1")
            self.db.execute("INSERT INTO receipt VALUES (?,?,?)", (command, payload, current + 1))
            return "applied", current + 1

    def query(self, page, size):
        """Fetch both the boundary and page under the same read transaction."""
        integer(page, "page", 1, 9999)
        integer(size, "size", 1, 9999)
        start = (page - 1) * size
        with self.db:
            self.db.execute("BEGIN")
            revision, total = self.db.execute("SELECT revision,total FROM meta").fetchone()
            records = self.db.execute(
                """SELECT part,label,present,amount,job,required
                FROM stock WHERE n>=? AND n<? ORDER BY n""",
                (start, start + size),
            ).fetchall()
        return revision, total, records


def project(records):
    rows = []
    for part, label, present, amount, job, required in records:
        record = dict(part=part, label=label, job=job, required=required)
        if present:
            record["on_hand"] = amount
        rows.append(record)
    return rows
