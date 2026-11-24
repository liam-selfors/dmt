# hotdocs-criterion: sha256:0f6b53374d8ed2b7711e2119eefb38621da83c5dfb60b9dd611c11b4f1f696f8
import integrity_tests


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


class FakeDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def count_query(self, sql):
        return "SELECT COUNT(*) AS dmt_count FROM (" + sql + ") dmt_c"

    def limit_query(self, sql, n):
        return "SELECT * FROM (" + sql + ") dmt_s LIMIT " + str(n)

    def string_literal(self, value):
        return "'" + str(value).replace("'", "''") + "'"

    def bind(self, manifest):
        return self


class FakeConnection:
    def __init__(self):
        self.calls = []

    def query(self, sql, *args, **kwargs):
        self.calls.append(sql)
        if "ERR_TABLE" in sql:
            raise RuntimeError("relation ERR_TABLE does not exist")
        violating = "FAIL_TABLE" in sql
        if sql.startswith("SELECT COUNT(*) AS dmt_count"):
            return [{"dmt_count": 2 if violating else 0}]
        if violating:
            return [{"customer_id": 7}, {"customer_id": 8}]
        return []

    def execute(self, sql, *args, **kwargs):
        return self.query(sql, *args, **kwargs)

    def close(self):
        pass


def make_test(tag, table):
    return integrity_tests.IntegrityTest(
        name="foreign_key__" + tag + "__fk_" + tag,
        unique_id="entity.shop." + tag,
        kind="foreign_key",
        constraint="fk_" + tag,
        mode="test",
        sql="SELECT customer_id FROM core." + table + " c WHERE customer_id IS NOT NULL",
    )


def test_summary_and_status_pass_fail_error():
    tests = [
        make_test("passing", "PASS_TABLE"),
        make_test("failing", "FAIL_TABLE"),
        make_test("erroring", "ERR_TABLE"),
    ]
    run = integrity_tests.run_tests(tests, FakeConnection(), FakeDialect())

    results = list(field(run, "results"))
    statuses = sorted(field(r, "status") for r in results)
    assert statuses == ["error", "fail", "pass"]

    assert dict(field(run, "summary")) == {"pass": 1, "fail": 1, "error": 1}
    assert field(run, "status") == "fail"


def test_status_pass_with_only_passes():
    tests = [
        make_test("passing_a", "PASS_TABLE"),
        make_test("passing_b", "PASS_TABLE"),
    ]
    run = integrity_tests.run_tests(tests, FakeConnection(), FakeDialect())

    assert dict(field(run, "summary")) == {"pass": 2, "fail": 0, "error": 0}
    assert field(run, "status") == "pass"