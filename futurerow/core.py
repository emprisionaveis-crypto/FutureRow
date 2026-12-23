"""Build a fresh copy of a small in-memory fixture for each probe."""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import math
import sqlite3 as sql

COLUMN = "__future_note"
CHILD = "__future_links"
PROBES = ("control", "column", "cascade", "both", "restrict")


class CaseError(ValueError):
    """The fixture cannot establish a meaningful baseline."""


def _ident(s):
    return '"' + s.replace('"', '""') + '"'


def _scalar(value):
    return (
        value is None
        or type(value) in (str, int)
        or (type(value) is float and math.isfinite(value))
    )


def _cell(v):
    # SQLite considers 1 and 1.0 equal in many comparisons. They have different storage.
    return type(v).__name__, v


def _validate(case):
    if not isinstance(case, dict):
        raise CaseError("A case must be a JSON object.")
    required = {"table", "setup", "key", "write", "expect"}
    missing = sorted(required - case.keys())
    extra = sorted(case.keys() - required - {"params", "name"})
    if missing or extra:
        raise CaseError(f"Check case fields. Missing {missing}, unknown {extra}.")
    if any(
        not isinstance(case[k], str) or not case[k].strip() for k in ("setup", "table", "write")
    ):
        raise CaseError("Provide nonempty setup, table and write strings.")
    if case["key"] is None or type(case["key"]) not in (int, str):
        raise CaseError("key must identify a single existing integer or text primary key.")
    if not isinstance(case["expect"], dict) or not case["expect"]:
        raise CaseError("Specify the final value of at least one changed field in expect.")
    if not all(isinstance(k, str) and _scalar(v) for k, v in case["expect"].items()):
        raise CaseError("Expected fields must have scalar JSON values.")
    params = case.get("params", [])
    if not isinstance(params, (dict, list)) or not all(
        _scalar(v) for v in (params.values() if isinstance(params, dict) else params)
    ):
        raise CaseError("params must be an array or object of scalar values.")


def _authorizer(setup):
    allowed = {
        sql.SQLITE_SELECT,
        sql.SQLITE_READ,
        sql.SQLITE_INSERT,
        sql.SQLITE_DELETE,
        sql.SQLITE_UPDATE,
        sql.SQLITE_RECURSIVE,
    }
    if setup:
        allowed.update(
            (
                sql.SQLITE_CREATE_TABLE,
                sql.SQLITE_CREATE_INDEX,
                sql.SQLITE_CREATE_TRIGGER,
                sql.SQLITE_CREATE_VIEW,
            )
        )

    def permit(action, first, second, database, source):
        if action == sql.SQLITE_FUNCTION and (second or "").lower() not in {
            "load_extension",
            "writefile",
            "readfile",
        }:
            return sql.SQLITE_OK
        return sql.SQLITE_OK if action in allowed else sql.SQLITE_DENY

    return permit


def _memory():
    db = sql.connect(":memory:", isolation_level=None, cached_statements=0)
    db.setlimit(sql.SQLITE_LIMIT_ATTACHED, 0)
    db.setlimit(sql.SQLITE_LIMIT_LENGTH, 4_000_000)
    db.setlimit(sql.SQLITE_LIMIT_SQL_LENGTH, 1_000_000)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    remaining = 10000

    def budget():
        nonlocal remaining
        remaining -= 1
        return int(remaining < 0)

    db.set_progress_handler(budget, 1000)
    return db


def _healthy(db):
    return {
        "integrity": db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
        "foreign_keys": db.execute("PRAGMA foreign_key_check").fetchone() is None,
    }


def _tables(db):
    return [
        r[0]
        for r in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name"
        )
    ]


def _fields(db, table):
    return db.execute("PRAGMA table_xinfo(" + _ident(table) + ")").fetchall()


@dataclass(frozen=True)
class Target:
    table: str
    pk: str
    key: str | int
    fields: list[str]


def _prepare(db, case):
    db.set_authorizer(_authorizer(True))
    try:
        db.executescript(case["setup"])
    finally:
        db.set_authorizer(None)
    if not all(_healthy(db).values()):
        raise CaseError("The initial fixture fails SQLite checks.")
    table = case["table"]
    if table not in _tables(db):
        raise CaseError("Use the exact name of a table created in setup.")
    info = _fields(db, table)
    fields = [r[1] for r in info]
    pk = [r[1] for r in info if r[5]]
    if len(pk) != 1 or any(r[6] for r in info):
        raise CaseError("Use one declared primary key and ordinary target columns.")
    if (
        COLUMN in {n.lower() for n in fields}
        or db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name=? COLLATE NOCASE", (CHILD,)
        ).fetchone()
    ):
        raise CaseError("The fixture already uses a reserved probe name.")
    target = Target(table, pk[0], case["key"], fields)
    if not set(case["expect"]) <= set(fields) - set(pk):
        raise CaseError("expect must name existing non-key fields.")
    row = _row(db, target)
    if row is None or _cell(row[target.pk]) != _cell(target.key):
        raise CaseError("No matching row. Check the key and its storage type.")
    if all(_cell(row[k]) == _cell(v) for k, v in case["expect"].items()):
        raise CaseError("The fixture already has the expected values. Choose a real change.")
    return target


def _row(db, t):
    cursor = db.execute(f"SELECT * FROM {_ident(t.table)} WHERE {_ident(t.pk)}=?", (t.key,))
    values = cursor.fetchone()
    return (
        None
        if values is None
        else dict(zip((c[0] for c in cursor.description), values, strict=True))
    )


def _additions(t, probe):
    table, pk = _ident(t.table), _ident(t.pk)
    statements = []
    if probe in ("column", "both"):
        statements.extend(
            [
                (f"ALTER TABLE {table} ADD COLUMN {COLUMN} TEXT NOT NULL DEFAULT 'empty'", ()),
                (f"UPDATE {table} SET {COLUMN}='kept' WHERE {pk}=?", (t.key,)),
            ]
        )
    if probe in ("cascade", "both", "restrict"):
        action = "RESTRICT" if probe == "restrict" else "CASCADE"
        statements.extend(
            [
                (
                    f"CREATE TABLE {CHILD} (id INTEGER PRIMARY KEY, owner NOT NULL "
                    f"REFERENCES {table}({pk}) ON DELETE {action})",
                    (),
                ),
                (f"INSERT INTO {CHILD} VALUES (1, ?), (2, ?)", (t.key, t.key)),
            ]
        )
    return statements


def _data(db, table, columns=None):
    selection = ", ".join(map(_ident, columns)) if columns else "*"
    result = Counter()
    for i, row in enumerate(db.execute(f"SELECT {selection} FROM {_ident(table)}")):
        if i >= 10000:
            raise CaseError("Keep fixtures to 10,000 rows per table or fewer.")
        result[tuple(map(_cell, row))] += 1
    return result


def _snapshot(db, t):
    return {
        name: _data(db, name, t.fields if name == t.table else None)
        for name in _tables(db)
        if name != CHILD
    }


def _plan(db, case, target, probe):
    initial = _snapshot(db, target)
    for statement, args in _additions(target, probe):
        db.execute(statement, args)
    if _snapshot(db, target) != initial:
        raise CaseError("Adding the probe altered existing data. Check triggers on the target.")
    before = _row(db, target)
    if probe in ("column", "both") and before[COLUMN] != "kept":
        raise CaseError("Could not seed the added column.")
    return initial, before


def _apply(db, case):
    db.execute("BEGIN")
    db.set_authorizer(_authorizer(False))
    try:
        cursor = db.execute(case["write"], case.get("params", []))
        for _ in cursor:  # consume RETURNING rows before COMMIT
            pass
    finally:
        db.set_authorizer(None)
    db.commit()


def _inspect(db, case, t, initial, before):
    after = _row(db, t)
    issues = []
    if after is None:
        issues.append({"kind": "missing_row", "table": t.table})
    else:
        for field, value in (before | case["expect"]).items():
            if _cell(value) != _cell(after[field]):
                kind = (
                    "future_column_reset"
                    if field == COLUMN
                    else "expectation_failed"
                    if field in case["expect"]
                    else "field_changed"
                )
                issues.append({"kind": kind, "table": t.table, "field": field})
    if CHILD in _tables(db):
        rows = db.execute(f"SELECT id, owner FROM {CHILD} ORDER BY id").fetchall()
        if rows != [(1, t.key), (2, t.key)]:
            issues.append(
                {"kind": "links_changed", "table": CHILD, "before": 2, "after": len(rows)}
            )
    current = _snapshot(db, t)
    # Remove the selected row once on either side. Every other row must be unchanged.
    old = tuple(_cell(before[k]) for k in t.fields)
    initial[t.table][old] -= 1
    if after is not None:
        current[t.table][tuple(_cell(after[k]) for k in t.fields)] -= 1
    for table, prior in initial.items():
        if prior != current[table]:
            issues.append(
                {
                    "kind": "other_rows_changed",
                    "table": table,
                    "removed": (prior - current[table]).total(),
                    "added": (current[table] - prior).total(),
                }
            )
    return issues


def _trial(source, case, target, probe):
    result = {"probe": probe, "issues": [], "checks": None}
    with closing(_memory()) as db:
        source.backup(db)
        try:
            initial, before = _plan(db, case, target, probe)
        except (sql.Error, CaseError) as exc:
            return result | {"status": "inconclusive", "reason": str(exc)}
        try:
            _apply(db, case)
        except sql.Error as exc:
            return result | {"status": "blocked", "reason": str(exc)}
        checks = _healthy(db)
        issues = _inspect(db, case, target, initial, before)
        status = "changed" if issues or not all(checks.values()) else "pass"
        return result | {"status": status, "issues": issues, "checks": checks}


def check(case):
    """Run a control and four isolated futures. No input database file is opened."""
    _validate(case)
    try:
        with closing(_memory()) as source:
            target = _prepare(source, case)
            base = _trial(source, case, target, "control")
            trials = [base]
            if base["status"] != "pass":
                status = "inconclusive"
            else:
                trials.extend(_trial(source, case, target, p) for p in PROBES[1:])
                states = {t["status"] for t in trials}
                status = (
                    "inconclusive"
                    if "inconclusive" in states
                    else "pass"
                    if states == {"pass"}
                    else "fail"
                )
    except (sql.Error, OverflowError, UnicodeError) as exc:
        raise CaseError(f"Check the SQL fixture and parameter types. {exc}") from exc
    return {"format": 1, "sqlite": sql.sqlite_version, "status": status, "trials": trials}


def _terminated(statement):
    stripped = statement.rstrip()
    if sql.complete_statement(stripped):
        return stripped
    if sql.complete_statement(stripped + ";"):
        return stripped + ";"
    return stripped + "\n;"


def replay_sql(case, probe):
    """Emit a self-contained script for a disposable, empty SQLite database."""
    _validate(case)
    if probe not in PROBES:
        raise CaseError("Unknown probe.")
    params = case.get("params", [])
    values = list(params.values()) if isinstance(params, dict) else list(params)
    if any(isinstance(v, str) and "\0" in v for v in [case["key"], *values]):
        raise CaseError("SQLite cannot render parameters containing NUL as SQL literals.")
    output = [
        "-- Run only in a fresh :memory: database. Includes the complete fixture.",
        "PRAGMA foreign_keys=ON;",
        "PRAGMA trusted_schema=OFF;",
        _terminated(case["setup"]),
    ]
    try:
        with closing(_memory()) as db:
            t = _prepare(db, case)
            select = f"SELECT * FROM {_ident(t.table)};"
            if probe in ("cascade", "both", "restrict"):
                select += f"\nSELECT * FROM {CHILD};"
            for stmt, args in _additions(t, probe):
                traces = []
                db.set_trace_callback(traces.append)
                db.execute(stmt, args)
                db.set_trace_callback(None)
                if not traces:
                    raise CaseError("Cannot expand this fixture.")
                output.append(traces[0] + ";")
            traces = []
            db.set_trace_callback(traces.append)
            try:
                _apply(db, case)
            except sql.Error:
                if len(traces) < 2:
                    raise CaseError("This statement cannot be prepared for replay.") from None
            if len(traces) < 2 or traces[0].upper() != "BEGIN":
                raise CaseError("No statement available for replay.")
            output.extend(
                [
                    "-- Before",
                    select,
                    "BEGIN;",
                    _terminated(traces[1]),
                    "COMMIT;",
                    "-- After",
                    select,
                    "PRAGMA integrity_check;",
                    "PRAGMA foreign_key_check;",
                ]
            )
    except (sql.Error, OverflowError, UnicodeError) as exc:
        raise CaseError(f"Cannot prepare the replay. {exc}") from exc
    return "\n".join(output) + "\n"
