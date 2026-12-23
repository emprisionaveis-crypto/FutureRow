"""Command line interface for FutureRow."""

import argparse
import json
from pathlib import Path
import sys
from . import CaseError, check, replay_sql, __version__
from .core import PROBES


def describe(issue):
    kind, table = issue["kind"], issue["table"]
    if kind == "future_column_reset":
        return f"{table}.{issue['field']} changed after the write"
    if kind == "links_changed":
        return f"{issue['before']} linked rows became {issue['after']}"
    if kind == "other_rows_changed":
        return f"{table} lost {issue['removed']} other rows and gained {issue['added']}"
    if kind == "missing_row":
        return f"The selected row disappeared from {table}"
    if kind == "field_changed":
        return f"The write also changed {table}.{issue['field']}"
    return f"Unexpected final value in {table}.{issue['field']}"


def report_text(report):
    lines = [f"SQLite {report['sqlite']}   {report['status'].upper()}"]
    for trial in report["trials"]:
        lines.append(f"{trial['probe']:<10} {trial['status']}")
        if "reason" in trial:
            lines.append("  " + trial["reason"])
        for issue in trial["issues"]:
            lines.append("  " + describe(issue))
        if trial["checks"]:
            for test, passed in trial["checks"].items():
                if not passed:
                    lines.append(f"  SQLite check failed ({test})")
    if report["trials"][0]["status"] != "pass":
        lines.append(
            "Fix the original write or the expected row before testing schema changes."
        )
    elif report["status"] == "fail":
        lines.append(
            "Check which fields the write replaces. Try an UPDATE limited to those fields."
        )
    return "\n".join(lines)


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise CaseError(f"Duplicate JSON key {k!r}.")
        result[k] = v
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="futurerow",
        description="Check a SQLite write on five in-memory copies.",
        epilog="Try python -m futurerow examples/replace.json, then examples/update.json.",
    )
    parser.add_argument("case", help="Trusted JSON fixture, or - for stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="Print the report as JSON")
    mode.add_argument(
        "--replay", choices=PROBES, help="Print runnable SQL, including fixture values"
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    try:
        raw = (
            sys.stdin.read()
            if args.case == "-"
            else Path(args.case).read_text(encoding="utf-8-sig")
        )
        case = json.loads(raw, object_pairs_hook=unique)
        if args.replay:
            print(replay_sql(case, args.replay), end="")
            return 0
        result = check(case)
    except (ValueError, OSError, RecursionError) as exc:
        print(f"Cannot run this case. {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else report_text(result))
    return {"pass": 0, "fail": 1, "inconclusive": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
