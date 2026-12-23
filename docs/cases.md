# Writing a case

The fixture describes one edit to an existing row. A useful fixture has a second row that would catch a missing `WHERE` clause.

| Field | What to put in it |
| --- | --- |
| `setup` | Trusted SQL to create ordinary tables and seed synthetic data. Indexes, views and triggers are allowed. Omit transaction control and pragmas. |
| `table` | Exact table name. Use one declared primary key. |
| `key` | The existing key as a string or integer. A text key needs quotes even when it contains only digits. |
| `write` | A single SQLite statement. Use positional or named placeholders. |
| `params` | Optional array for `?` or object for named parameters. Omit the prefix on a named key. |
| `expect` | Final values for the fields you intend to change. Use strings, finite numbers or null. At least one value must differ from the fixture. |
| `name` | Optional note for readers. |

Use a different fixture for each write. For example, [reimport.json](../examples/reimport.json) already loses two dependent rows before any schema change. The control stops the run. Replace its write with `UPDATE messages SET body=?2 WHERE ref=?1` to keep the positional arguments in the same order.

## What the probes do

| Probe | Addition | What a failure tells you |
| --- | --- | --- |
| control | None | The original edit failed or changed more than expected. Fix the fixture or write first. |
| column | A text field set to `kept` on the selected row with a default of `empty` | The write reset the new field or assumed a fixed column count. |
| cascade | Two references with `ON DELETE CASCADE` | Replacing or deleting the parent can remove its dependents. |
| both | The field and cascading references | The same write can cause both losses. |
| restrict | Two references with `ON DELETE RESTRICT` | Deletion of a referenced parent can block the edit. |

Each probe starts from a separate backup of the same in-memory fixture. Foreign keys are on. If seeding a column fires a trigger that changes existing data, the probe is inconclusive.

The comparison checks values and SQLite storage classes, including unchanged rows as multisets. It ignores row order, hidden row IDs, the internal sequence table and derived view results. Other tables are protected too. A trigger that writes an audit record will count as another change. The names `__future_note` and `__future_links` are reserved.

## Reading the report

| Exit | Overall status | Next action |
| --- | --- | --- |
| 0 | pass | All tested edits met the declared expectation. |
| 1 | fail | Read the affected probe. A completed write can be `changed`. A rejected one is `blocked`. |
| 2 | inconclusive or invalid input | Check the control, trigger behavior, parameter types and SQL errors. An invalid file writes a diagnostic to stderr. |

Use `--json` for a format 1 object with the SQLite version, status and trials. Each trial includes issues and, after a successful write, SQLite integrity and foreign key checks. A failed control stops future probes. With `--replay`, the exit code only reports whether the SQL could be generated. Replace sensitive values before sharing any SQL or error output.

## Scope

Keep fixtures small and deterministic. The tool limits table scans to 10,000 rows per table and caps SQL execution work. It accepts neither attached databases nor schema changes inside a write. SQLite still runs locally with the privileges of your process. Review all SQL before running it. Avoid virtual tables, generated columns on the target, time-dependent triggers and extension functions.

A pass covers only the rows, constraints and statement you gave it. It says nothing about concurrent writers or how the host application handles a failed save.

## Background

- [SQLite conflict resolution](https://www.sqlite.org/lang_conflict.html) describes when REPLACE removes an existing row.
- [Foreign keys](https://www.sqlite.org/foreignkeys.html) explains the difference between CASCADE and RESTRICT.
- [UPSERT](https://www.sqlite.org/lang_upsert.html) documents the targeted update in the third example.
- [aiusage change log](https://github.com/juliantanx/aiusage/blob/main/CHANGELOG.md) records a reimport that dropped associated tool calls. The local fixture uses invented data.
- [SQLite Contract Rehearsal](https://github.com/KanadeK/sqlite-contract-rehearsal) is useful when you have a migration and want to exercise old clients against it. [Strata](https://github.com/illusionoftalha/strata) compares existing snapshots. FutureRow generates the extra field and references from the current fixture.
