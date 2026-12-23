# Reproduce a write

Run `python -m unittest discover -s tests` from the project root. The suite uses the Python standard library.

For a false positive, include a small JSON case and the output of `python -m futurerow path/to/case.json --json`. Replace actual names and identifiers. Say which change the application intended and whether a trigger ran. A complete database is unnecessary.

For a new probe, add a failing write and a control that preserves the data. Include a case where preparing the probe itself changes the fixture. Keep every connection in memory.

Run `python -m tools.check_writes` to compare UPDATE, REPLACE and UPSERT across 50 integer and 50 text keys. The text fixtures include quotes and accented characters.
