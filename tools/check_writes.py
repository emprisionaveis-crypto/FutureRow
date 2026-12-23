"""Run from the source root with python -m tools.check_writes."""
from futurerow import check

WRITES = {
    "UPDATE t SET v=:v WHERE k=:id": "pass",
    "REPLACE INTO t(k,v) VALUES (:id,:v)": "fail",
    "INSERT INTO t(k,v) VALUES (:id,:v) ON CONFLICT(k) DO UPDATE SET v=excluded.v": "pass",
}


def main():
    for i in range(100):
        if i % 2:
            key = f"registro '{i}' • ação"
            literal = "'" + key.replace("'", "''") + "'"
            storage = "TEXT"
        else:
            key = i - 50
            literal = str(key)
            storage = "INTEGER"
        fixture = {
            "setup": (
                f"CREATE TABLE t(k {storage} PRIMARY KEY, v TEXT) STRICT;"
                f"INSERT INTO t VALUES ({literal}, 'before');"
            ),
            "table": "t",
            "key": key,
            "params": {"v": f"after {i}", "id": key},
            "expect": {"v": f"after {i}"},
        }
        for write, status in WRITES.items():
            result = check(fixture | {"write": write})
            if result["status"] != status:
                raise AssertionError((key, write, result))
    print("300 checks matched the expected result across 100 primary keys.")


if __name__ == "__main__":
    main()
