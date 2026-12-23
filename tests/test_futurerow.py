from contextlib import closing, redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
from unittest import TestCase, mock

from futurerow import CaseError, check, replay_sql
from futurerow.__main__ import main


def case(name="update", **updates):
    file = Path(__file__).resolve().parents[1] / "examples" / (name + ".json")
    return json.loads(file.read_text(encoding="utf-8")) | updates


class Probes(TestCase):
    def test_replace_passes_integrity_and_loses_data(self):
        report = check(case("replace"))
        self.assertEqual(report["status"], "fail")
        self.assertEqual(
            [r["status"] for r in report["trials"]],
            ["pass", "changed", "changed", "changed", "blocked"],
        )
        both = report["trials"][3]
        self.assertTrue(all(both["checks"].values()))
        self.assertEqual(
            [i["kind"] for i in both["issues"]], ["future_column_reset", "links_changed"]
        )
        self.assertEqual(both["issues"][1]["after"], 0)

    def test_update_and_upsert(self):
        for name in ("update", "upsert"):
            with self.subTest(name=name):
                r = check(case(name))
                self.assertEqual(r["status"], "pass")
                self.assertEqual(len(r["trials"]), 5)

    def test_replace_with_implicit_column_count_is_blocked(self):
        report = check(case(write="REPLACE INTO docs VALUES(:id, :new)"))
        self.assertEqual(report["trials"][1]["status"], "blocked")

    def test_current_schema_already_loses_rows(self):
        r = check(case("reimport"))
        self.assertEqual(r["status"], "inconclusive")
        self.assertEqual(len(r["trials"]), 1)
        self.assertEqual(r["trials"][0]["issues"][0]["removed"], 2)

    def test_overbroad_update(self):
        r = check(case(write="UPDATE docs SET title=:new"))
        self.assertEqual(r["trials"][0]["issues"][0]["kind"], "other_rows_changed")

    def test_missing_row_is_not_success(self):
        r = check(case(write="DELETE FROM docs WHERE id=:id"))
        self.assertEqual(r["trials"][0]["issues"][0]["kind"], "missing_row")

    def test_no_op_is_not_success(self):
        r = check(case(write="UPDATE docs SET title=:new WHERE 0"))
        self.assertEqual(r["status"], "inconclusive")
        self.assertEqual(r["trials"][0]["issues"][0]["kind"], "expectation_failed")
        with self.assertRaises(CaseError):
            check(case(expect={"title": "Minutes"}))

    def test_null_and_storage_types(self):
        cfg = case(
            setup="CREATE TABLE docs(id INTEGER PRIMARY KEY, title); INSERT INTO docs VALUES (7,1)"
        )
        for value in [None, 1.0, "1"]:
            self.assertEqual(
                check(cfg | {"params": {"id": 7, "new": value}, "expect": {"title": value}})[
                    "status"
                ],
                "pass",
            )

    def test_strict_returning_and_named_identifier(self):
        cfg = case(
            table='e"mail',
            key="a'b",
            setup="""
          CREATE TABLE "e""mail"("from" TEXT PRIMARY KEY, title TEXT) STRICT, WITHOUT ROWID;
          INSERT INTO "e""mail" VALUES ('a''b','draft');
        """,
            write='UPDATE "e""mail" SET title=? WHERE "from"=? RETURNING *',
            params=["Final minutes", "a'b"],
        )
        self.assertEqual(check(cfg)["status"], "pass")

    def test_parameter_escaping_in_replay(self):
        value = "quote ' and ? and --"
        cfg = case(params={"id": 7, "new": value}, expect={"title": value})
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(replay_sql(cfg, "both"))
            self.assertEqual(
                db.execute("SELECT title FROM docs WHERE id=7").fetchone()[0], value
            )
            self.assertEqual(db.execute("SELECT count(*) FROM __future_links").fetchone()[0], 2)

    def test_replay_matches_real_loss(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(replay_sql(case("replace"), "both"))
            self.assertEqual(
                db.execute("SELECT __future_note FROM docs WHERE id=7").fetchone()[0], "empty"
            )
            self.assertEqual(db.execute("SELECT count(*) FROM __future_links").fetchone()[0], 0)

    def test_existing_field_must_survive(self):
        cfg = case(
            "replace",
            setup="""CREATE TABLE docs(id INTEGER PRIMARY KEY, title, other);
                                      INSERT INTO docs VALUES (7,'x',42);""",
        )
        self.assertEqual(check(cfg)["trials"][0]["issues"][0]["kind"], "field_changed")

    def test_probe_trigger_is_inconclusive(self):
        cfg = case(
            setup=case()["setup"]
            + """
          CREATE TRIGGER mark AFTER UPDATE ON docs WHEN NEW.title = OLD.title
          BEGIN UPDATE docs SET title='triggered' WHERE id=7; END;"""
        )
        r = check(cfg)
        self.assertEqual(r["status"], "inconclusive")
        self.assertEqual(r["trials"][1]["status"], "inconclusive")

    def test_bad_key_reserved_name_and_bad_inputs(self):
        for c in [
            case(key="7"),
            case(key=5),
            case(expect={"id": 8}),
            case(key=True),
            case(expect={}),
            case(foo="ignored"),
            {},
            case(params=[float("nan")]),
            case(setup=case()["setup"] + "ALTER TABLE docs ADD COLUMN __FUTURE_NOTE TEXT"),
            case(setup="CREATE TABLE docs(id, title, PRIMARY KEY(id,title))"),
            case(setup="CREATE TABLE docs(id, title)"),
        ]:
            with self.subTest(c=c), self.assertRaises(CaseError):
                check(c)

    def test_attached_files_pragmas_and_multiple_writes_are_rejected(self):
        for setup in ["ATTACH ':memory:' AS other;", "PRAGMA foreign_keys=OFF;"]:
            with self.assertRaises(CaseError):
                check(case(setup=setup + case()["setup"]))
        for write in [
            "DROP TABLE docs",
            "PRAGMA foreign_keys=OFF",
            "SELECT 1; DELETE FROM docs",
        ]:
            self.assertEqual(check(case(write=write))["trials"][0]["status"], "blocked")

    def test_bad_write_is_an_inconclusive_control(self):
        r = check(case(write="UPDATE missing SET title='x'"))
        self.assertEqual(r["status"], "inconclusive")
        self.assertEqual(r["trials"][0]["status"], "blocked")

    def test_cli_streams_and_exit_codes(self):
        for name, code in [("replace", 1), ("update", 0), ("reimport", 2)]:
            with (
                mock.patch.object(sys, "stdin", StringIO(json.dumps(case(name)))),
                redirect_stdout(StringIO()) as out,
            ):
                self.assertEqual(main(["-", "--json"]), code)
                self.assertIn("trials", json.loads(out.getvalue()))

    def test_cli_rejects_duplicate_keys(self):
        with (
            mock.patch.object(sys, "stdin", StringIO('{"a":1,"a":2}')),
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(main(["-"]), 2)
            self.assertIn("Duplicate JSON", err.getvalue())
