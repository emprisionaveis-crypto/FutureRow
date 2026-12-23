# FutureRow

[Guia em português](docs/pt-BR.md)

A user renames a document. The title changes, the two attachments disappear, and SQLite still reports a healthy database.

FutureRow runs your current SQL against four possible changes to a small SQLite schema. You can try an extra column or a pair of related rows before you have a migration to test.

## Reproduce the loss

Use Python 3.11 or later with SQLite 3.37 or later. Run these commands in the directory containing this README. The examples use the standard library.

```sh
python -m futurerow examples/replace.json
```

The command exits with **1**. The original schema passes. The combined test finds both changes.

```text
both       changed
  docs.__future_note changed after the write
  2 linked rows became 0
restrict   blocked
  FOREIGN KEY constraint failed
```

The example writes a complete replacement row. On a key conflict, SQLite deletes the old row first. That deletes its attachments through a foreign key and resets any omitted fields to their defaults.

Here the editor only needs to change the title. Try the narrower write.

```sh
python -m futurerow examples/update.json
```

All five runs should pass. If a record might be new, [the UPSERT example](examples/upsert.json) inserts it or updates the title on conflict. FutureRow exercises the existing-row path.

## Try a write from your app

Copy [examples/update.json](examples/update.json). Replace the setup SQL with a small fixture that creates a table and inserts two rows. Set `key` to the primary key of one row. Put the old client's statement in `write` and the final values of the fields it should change in `expect`.

Every other field and every other row should survive. If your operation intentionally deletes related rows, this contract does not fit that operation.

```sh
python -m futurerow examples/replace.json --json
python -m futurerow examples/replace.json --replay both
```

The second command prints a complete SQL reproduction with the fixture and parameter values. Use only trusted, synthetic input. Run the reproduction in a new empty database.

## Use in tests

```python
import json
from pathlib import Path
from futurerow import check

case = json.loads(Path("examples/update.json").read_text(encoding="utf-8"))
report = check(case)
assert report["status"] == "pass", report["trials"]
```

Install the local package with `python -m pip install .` if you need the `futurerow` command outside this directory. Run the suite with `python -m unittest discover -s tests`.

[Case format and limits](docs/cases.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
