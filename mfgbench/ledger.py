"""Manufacturing checks independently expressed using SQLite relations."""

from contextlib import closing
import sqlite3

from .jsonio import integer


def _keys(values):
    if any(type(v) is not str or not v.strip() for v in values):
        raise ValueError("expected nonblank identifiers")


def _validate(part, locations, postings, as_of):
    _keys([part])
    sites = set()
    for plant, bin_id in locations:
        _keys([plant, bin_id])
        if (plant, bin_id) in sites:
            raise ValueError("repeated location")
        sites.add((plant, bin_id))
    last = 0
    for plant, number, day, posted, bin_id, delta, reverses in postings:
        _keys([plant, number, bin_id])
        if reverses is not None:
            _keys([reverses])
        integer(day, "day", 1)
        last = integer(posted, "posting order", last + 1)
        if not integer(delta, "pieces", -(10**9), 10**9) or (plant, bin_id) not in sites:
            raise ValueError("expected a movement at a known location")
    for day, limit in as_of:
        integer(day, "day")
        integer(limit, "watermark")


def ledger(part, locations, postings, as_of):
    """Replay what was known at a watermark, in the caller's exact location order."""
    _validate(part, locations, postings, as_of)
    seen, undone, disposition = {}, set(), []
    for plant, number, day, at, bin_id, delta, reverses in postings:
        key = (plant, number)
        intent = day, bin_id, delta, reverses
        if key in seen:
            if seen[key][0] != intent:
                raise ValueError("conflicting movement")
            disposition.append("duplicate")
            continue
        if reverses is not None:
            original = plant, reverses
            if (
                original in undone
                or original not in seen
                or seen[original][0] != (day, bin_id, -delta, None)
            ):
                raise ValueError("invalid reversal")
            undone.add(original)
            disposition.append("reversal")
        else:
            disposition.append("applied")
        seen[key] = intent, at
    balances = []
    for end, watermark in as_of:
        totals = {tuple(location): 0 for location in locations}
        for (plant, _), ((day, bin_id, pieces, _), posted) in seen.items():
            if day <= end and posted <= watermark:
                totals[plant, bin_id] += pieces
        balances.append(list(totals.values()))
    return dict(part=part, disposition=disposition, balances=balances)


def sqlite_ledger(part, locations, postings, as_of):
    _validate(part, locations, postings, as_of)
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE move(plant, doc, day, posted, bin, pieces, reversal);
            CREATE TABLE site(plant, bin);
            CREATE VIEW ranked AS SELECT *, ROW_NUMBER() OVER
                (PARTITION BY plant,doc ORDER BY posted) AS seq FROM move;
            CREATE VIEW entry AS SELECT * FROM ranked WHERE seq=1;
        """)
        db.executemany("INSERT INTO move VALUES(?,?,?,?,?,?,?)", postings)
        db.executemany("INSERT INTO site VALUES(?,?)", locations)
        if db.execute("""SELECT 1 FROM entry e JOIN move m USING(plant,doc)
          WHERE (e.day,e.bin,e.pieces,e.reversal) IS NOT (m.day,m.bin,m.pieces,m.reversal)
          UNION ALL
          SELECT 1 FROM entry r WHERE r.reversal IS NOT NULL AND NOT EXISTS(
            SELECT 1 FROM entry e WHERE r.plant=e.plant AND r.reversal=e.doc
            AND r.bin=e.bin AND e.day=r.day AND e.posted<r.posted
            AND e.pieces=-r.pieces AND e.reversal IS NULL)
          UNION ALL
          SELECT 1 FROM entry WHERE reversal IS NOT NULL
            GROUP BY plant,reversal HAVING COUNT(*)>1""").fetchone():
            raise ValueError("conflicting movement or reversal")
        states = db.execute("""SELECT CASE WHEN seq>1 THEN 'duplicate'
            WHEN reversal IS NULL THEN 'applied' ELSE 'reversal' END FROM ranked ORDER BY posted""")
        results = [
            [
                n
                for (n,) in db.execute(
                    """SELECT COALESCE(SUM(pieces),0)
            FROM site s LEFT JOIN entry e ON s.plant=e.plant AND s.bin=e.bin
            AND day<=? AND posted<=? GROUP BY s.rowid ORDER BY s.rowid""",
                    window,
                )
            ]
            for window in as_of
        ]
        return dict(part=part, disposition=[s for (s,) in states], balances=results)


def sqlite_bom(versions, orders):
    """Choose the latest effective configuration along every path, then add the leaves."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE edge(parent,start,child,factor,PRIMARY KEY(parent,start,child))")
        revisions = set()
        for parent, start, children in versions:
            if not children or (parent, start) in revisions:
                raise ValueError("empty or duplicate assembly")
            revisions.add((parent, start))
            db.executemany(
                "INSERT INTO edge VALUES(?,?,?,?)",
                ((parent, start, child, integer(f, "factor", 1)) for child, f in children.items()),
            )
        results = []
        for job, day, root, count in orders:
            rows = db.execute(
                """
            WITH RECURSIVE active AS (
              SELECT * FROM edge e WHERE start=(
                SELECT MAX(start) FROM edge WHERE parent=e.parent AND start<=?)),
            walk(part,units,path,cycle) AS (
                SELECT ?,?,','||hex(?)||',',0
                UNION ALL
                SELECT child,units*factor,path||hex(child)||',',
                       instr(path,','||hex(child)||',')>0
                FROM walk JOIN active ON part=parent WHERE NOT cycle)
            SELECT part, SUM(units), MAX(cycle),
                (SELECT max(start) FROM active WHERE parent=part),
                EXISTS(SELECT 1 FROM edge WHERE parent=part)
                FROM walk GROUP BY part""",
                (day, root, count, root),
            )
            config, leaves = {}, {}
            for part, qty, cycle, rev, assembly in rows:
                if cycle or (assembly and rev is None) or type(qty) is not int:
                    raise ValueError("invalid assembly, cycle or overflow")
                if assembly:
                    config[part] = rev
                else:
                    leaves[part] = qty
            if root not in config:
                raise ValueError("unknown assembly")
            results.append([job, config, leaves])
        return results


def sqlite_queue(available, held, queue):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE stock(part PRIMARY KEY, available)")
        db.execute("CREATE TABLE demand(job UNIQUE, part, required)")
        db.executemany(
            "INSERT INTO stock VALUES(?,?)", ((p, n - held[p]) for p, n in available.items())
        )
        db.executemany("INSERT INTO demand VALUES(?,?,?)", queue)
        rows = db.execute("""
            WITH running AS (
              SELECT d.rowid AS seq,job,required,available-SUM(required)
                OVER (PARTITION BY d.part ORDER BY d.rowid) AS remaining
              FROM demand d JOIN stock USING(part))
            SELECT job, max(0,min(required,remaining+required)),
                   min(required,max(0,-remaining)), max(0,remaining) FROM running ORDER BY seq""")
        result = [list(r) for r in rows]
        if len(result) != len(queue):
            raise ValueError("missing stock")
        return result
