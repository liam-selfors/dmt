# hotdocs-criterion: sha256:f5e9c4263fae665fb8725b7f6bccf4f8dec3a334e803482f1279fc2274862b2d
"""AC-ITEST-004: TestRun.summary and status are computed from the results.

Given results pass, fail, error -> summary {"pass": 1, "fail": 1, "error": 1}, status fail
Given results pass, pass        -> summary {"pass": 2, "fail": 0, "error": 0}, status pass
Given results pass, fail        -> summary {"pass": 1, "fail": 1, "error": 0}, status fail
Given results pass, error       -> summary {"pass": 1, "fail": 0, "error": 1}, status fail
"""

import pytest

import integrity_tests


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def plain(value):
    return getattr(value, "value", value)


# ---------------------------------------------------------------------------
# Stand-in dialect: only the query-wrapping hooks a test runner needs, with
# exactly the base-dialect SQL shapes the interface documents.
# ---------------------------------------------------------------------------


class FakeDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)

    def bind(self, manifest):
        return self


# ---------------------------------------------------------------------------
# Stand-in connection: answers each test's SQL according to the outcome the
# test case wants (pass -> no rows, fail -> violating rows, error -> raises).
# Rows support both key and positional access; several common connection
# call shapes are offered.
# ---------------------------------------------------------------------------


class RowTuple(tuple):
    def __new__(cls, columns, values):
        obj = super().__new__(cls, values)
        obj._columns = list(columns)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return tuple.__getitem__(self, self._columns.index(key))
        return tuple.__getitem__(self, key)

    def keys(self):
        return list(self._columns)

    def get(self, key, default=None):
        try:
            return self[key]
        except (ValueError, IndexError):
            return default


class RowDict(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return dict.__getitem__(self, key)


class Result(list):
    def __init__(self, columns, rows):
        super().__init__(RowDict(zip(columns, r)) for r in rows)
        self._columns = list(columns)
        self._rows = [tuple(r) for r in rows]
        self.description = [(c, None, None, None, None, None, None) for c in columns]
        self._pos = 0

    def fetchall(self):
        out = [RowTuple(self._columns, r) for r in self._rows[self._pos:]]
        self._pos = len(self._rows)
        return out

    def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        row = RowTuple(self._columns, self._rows[self._pos])
        self._pos += 1
        return row

    def fetchmany(self, size=1):
        out = [RowTuple(self._columns, r) for r in self._rows[self._pos:self._pos + size]]
        self._pos += len(out)
        return out

    def close(self):
        pass


class FakeCursor:
    def __init__(self, conn):
        self._conn = conn
        self._result = None
        self.description = None

    def execute(self, sql, *args, **kwargs):
        self._result = self._conn._answer(sql)
        self.description = self._result.description
        return self

    def fetchall(self):
        return self._result.fetchall() if self._result is not None else []

    def fetchone(self):
        return self._result.fetchone() if self._result is not None else None

    def fetchmany(self, size=1):
        return self._result.fetchmany(size) if self._result is not None else []

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, outcomes):
        # outcomes: table marker -> "pass" | "fail" | "error"
        self._outcomes = outcomes

    def _answer(self, sql):
        text = str(sql)
        outcome = None
        for marker, out in self._outcomes.items():
            if marker in text:
                outcome = out
                break
        if outcome is None:
            return Result(["x"], [])
        if outcome == "error":
            raise RuntimeError("simulated warehouse error running " + text)
        violating = [(1, None), (2, None)] if outcome == "fail" else []
        if text.lstrip().upper().startswith("SELECT COUNT(*) AS DMT_COUNT"):
            return Result(["dmt_count"], [(len(violating),)])
        return Result(["id", "customer_id"], violating)

    def execute(self, sql, *args, **kwargs):
        return self._answer(sql)

    def query(self, sql, *args, **kwargs):
        return self._answer(sql)

    def fetch(self, sql, *args, **kwargs):
        return self._answer(sql)

    def fetchall(self, sql, *args, **kwargs):
        return self._answer(sql)

    def run(self, sql, *args, **kwargs):
        return self._answer(sql)

    def __call__(self, sql, *args, **kwargs):
        return self._answer(sql)

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def make_test(index, outcome):
    table = "t_" + outcome + "_" + str(index)
    return integrity_tests.IntegrityTest(
        name="check__" + table + "__ck_" + str(index),
        unique_id="entity.shop." + table,
        kind="check",
        constraint="ck_" + str(index),
        mode="test",
        sql="SELECT * FROM core." + table + " WHERE NOT (amount >= 0)",
    ), table


CASES = [
    (["pass", "fail", "error"], {"pass": 1, "fail": 1, "error": 1}, "fail"),
    (["pass", "pass"], {"pass": 2, "fail": 0, "error": 0}, "pass"),
    (["pass", "fail"], {"pass": 1, "fail": 1, "error": 0}, "fail"),
    (["pass", "error"], {"pass": 1, "fail": 0, "error": 1}, "fail"),
]


@pytest.mark.parametrize("outcomes, expected_summary, expected_status", CASES)
def test_ac_itest_004_summary_and_status(outcomes, expected_summary, expected_status):
    tests = []
    markers = {}
    for i, outcome in enumerate(outcomes):
        t, table = make_test(i, outcome)
        tests.append(t)
        markers[table] = outcome

    run = integrity_tests.run_tests(tests, FakeConnection(markers), FakeDialect())

    results = list(field(run, "results"))
    assert len(results) == len(outcomes)
    got_statuses = sorted(plain(field(r, "status")) for r in results)
    assert got_statuses == sorted(outcomes)

    summary = field(run, "summary")
    assert dict(summary) == expected_summary
    assert plain(field(run, "status")) == expected_status