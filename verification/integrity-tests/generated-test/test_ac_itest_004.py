# hotdocs-criterion: sha256:a266fa422e2fda7668029f89c9b0dad3e7cca09221662689b3b4c18ac2cb1248
"""AC-ITEST-004: TestRun.summary and status computed from result statuses."""

import integrity_tests


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PASS_MARK = "dmt_case_pass_tbl"
FAIL_MARK = "dmt_case_fail_tbl"
ERROR_MARK = "dmt_case_error_tbl"

FAIL_ROWS = [{"id": 1}, {"id": 2}]


class FakeDialect:
    """Stand-in dialect exposing the documented count/limit hooks."""

    name = "ansi"
    variant = None

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)

    def bind(self, manifest):
        return self


def _rows_for(sql):
    if ERROR_MARK in sql:
        raise RuntimeError("simulated warehouse error")
    base = FAIL_ROWS if FAIL_MARK in sql else []
    if "COUNT(*) AS dmt_count" in sql:
        return [{"dmt_count": len(base)}]
    return [dict(r) for r in base]


class Result(list):
    """List of row dicts that also behaves like a DB-API cursor result."""

    def __init__(self, rows):
        super().__init__(rows)
        cols = list(rows[0].keys()) if rows else []
        self.description = [(c, None, None, None, None, None, None) for c in cols]
        self._pos = 0

    def fetchall(self):
        tuples = [tuple(r.values()) for r in self[self._pos:]]
        self._pos = len(self)
        return tuples

    def fetchone(self):
        if self._pos >= len(self):
            return None
        row = tuple(self[self._pos].values())
        self._pos += 1
        return row

    def fetchmany(self, size=1):
        out = []
        for _ in range(size):
            r = self.fetchone()
            if r is None:
                break
            out.append(r)
        return out


class FakeCursor:
    def __init__(self):
        self._result = Result([])
        self.description = []

    def execute(self, sql, *args, **kwargs):
        self._result = Result(_rows_for(sql))
        self.description = self._result.description
        return self

    def fetchall(self):
        return self._result.fetchall()

    def fetchone(self):
        return self._result.fetchone()

    def fetchmany(self, size=1):
        return self._result.fetchmany(size)

    def close(self):
        pass


class FakeConnection:
    def execute(self, sql, *args, **kwargs):
        return Result(_rows_for(sql))

    def query(self, sql, *args, **kwargs):
        return Result(_rows_for(sql))

    def fetchall(self, sql, *args, **kwargs):
        return Result(_rows_for(sql))

    def run_query(self, sql, *args, **kwargs):
        return Result(_rows_for(sql))

    def cursor(self):
        return FakeCursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _make_test(kind_name, mark):
    return integrity_tests.IntegrityTest(
        name="check__" + kind_name + "__ck_" + kind_name,
        unique_id="entity.shop." + kind_name,
        kind="check",
        constraint="ck_" + kind_name,
        mode="test",
        sql="SELECT * FROM core." + mark + " WHERE NOT (amount >= 0)",
    )


def test_summary_and_status_with_pass_fail_error():
    tests = [
        _make_test("a", PASS_MARK),
        _make_test("b", FAIL_MARK),
        _make_test("c", ERROR_MARK),
    ]
    run = integrity_tests.run_tests(tests, FakeConnection(), FakeDialect())

    results = list(field(run, "results"))
    assert len(results) == 3
    statuses = sorted(field(r, "status") for r in results)
    assert statuses == ["error", "fail", "pass"]

    assert dict(field(run, "summary")) == {"pass": 1, "fail": 1, "error": 1}
    assert field(run, "status") == "fail"


def test_status_pass_when_only_passes():
    tests = [_make_test("a", PASS_MARK), _make_test("d", PASS_MARK)]
    run = integrity_tests.run_tests(tests, FakeConnection(), FakeDialect())

    results = list(field(run, "results"))
    assert len(results) == 2
    assert all(field(r, "status") == "pass" for r in results)
    assert dict(field(run, "summary")) == {"pass": 2, "fail": 0, "error": 0}
    assert field(run, "status") == "pass"