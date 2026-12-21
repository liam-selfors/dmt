# hotdocs-criterion: sha256:98c04cd8dfe297644f4a50588cf11507555a88790466a63342f43a076e4943ff
"""AC-CONN-003: `?` placeholders are translated to each driver's parameter
style (oracledb `:1`, BigQuery `@p0` query parameters, databricks `:p0`),
quoted `?` characters are left alone, and params are bound in order."""

import dataclasses
import json
import sys
import types

import pytest

import connectors


SQL = "INSERT INTO t VALUES (?, ?, 'a?b')"
PARAMS = ["x", 2]


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _jsonable(value):
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _record(log_path, entry):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def _read_log(log_path, driver):
    if not log_path.exists():
        return []
    out = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("driver") == driver:
            out.append(entry)
    return out


def _inserts(entries):
    return [e for e in entries if isinstance(e.get("sql"), str) and "INSERT INTO t" in e["sql"]]


# --------------------------------------------------------------------------
# Generic DB-API style fakes (oracledb, databricks.sql)
# --------------------------------------------------------------------------


def _make_dbapi_classes(driver, log_path):
    class FakeCursor:
        def __init__(self):
            self.description = None
            self.rowcount = 0
            self.arraysize = 100

        def execute(self, sql, parameters=None, *args, **kwargs):
            if parameters is None:
                for key in ("parameters", "params"):
                    if key in kwargs:
                        parameters = kwargs[key]
                        break
            _record(log_path, {"driver": driver, "sql": sql, "params": _jsonable(parameters)})
            self.description = None
            self.rowcount = 1
            return self

        def fetchall(self):
            return []

        def fetchone(self):
            return None

        def fetchmany(self, *args, **kwargs):
            return []

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()
            return False

        def __iter__(self):
            return iter([])

    class FakeConnection:
        def __init__(self):
            self.autocommit = False
            self.call_timeout = 0
            self.timeout = 0

        def cursor(self, *args, **kwargs):
            return FakeCursor()

        def execute(self, sql, parameters=None, *args, **kwargs):
            cur = FakeCursor()
            cur.execute(sql, parameters, *args, **kwargs)
            return cur

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()
            return False

    return FakeConnection


def _install_oracledb(monkeypatch, log_path):
    FakeConnection = _make_dbapi_classes("oracledb", log_path)
    mod = types.ModuleType("oracledb")

    def connect(*args, **kwargs):
        return FakeConnection()

    class Error(Exception):
        pass

    class DatabaseError(Error):
        pass

    mod.connect = connect
    mod.Error = Error
    mod.DatabaseError = DatabaseError
    mod.Connection = FakeConnection
    mod.__version__ = "2.0.0"
    monkeypatch.setitem(sys.modules, "oracledb", mod)


def _install_databricks(monkeypatch, log_path):
    FakeConnection = _make_dbapi_classes("databricks", log_path)

    pkg = types.ModuleType("databricks")
    pkg.__path__ = []
    sql_mod = types.ModuleType("databricks.sql")

    def connect(*args, **kwargs):
        return FakeConnection()

    class Error(Exception):
        pass

    class DatabaseError(Error):
        pass

    sql_mod.connect = connect
    sql_mod.Error = Error
    sql_mod.DatabaseError = DatabaseError
    sql_mod.__version__ = "3.0.0"
    pkg.sql = sql_mod
    monkeypatch.setitem(sys.modules, "databricks", pkg)
    monkeypatch.setitem(sys.modules, "databricks.sql", sql_mod)


# --------------------------------------------------------------------------
# BigQuery fake
# --------------------------------------------------------------------------


def _install_bigquery(monkeypatch, log_path):
    google = types.ModuleType("google")
    google.__path__ = []
    cloud = types.ModuleType("google.cloud")
    cloud.__path__ = []
    bq = types.ModuleType("google.cloud.bigquery")

    class ScalarQueryParameter:
        def __init__(self, *args, **kwargs):
            names = ["name", "type_", "value"]
            values = dict(zip(names, args))
            values.update(kwargs)
            if "type" in values and "type_" not in values:
                values["type_"] = values["type"]
            self.name = values.get("name")
            self.type_ = values.get("type_")
            self.value = values.get("value")

    class ArrayQueryParameter:
        def __init__(self, *args, **kwargs):
            names = ["name", "array_type", "values"]
            values = dict(zip(names, args))
            values.update(kwargs)
            self.name = values.get("name")
            self.array_type = values.get("array_type")
            self.values = values.get("values")
            self.value = self.values

    class QueryJobConfig:
        def __init__(self, **kwargs):
            self.query_parameters = []
            for key, value in kwargs.items():
                setattr(self, key, value)

    class _Rows(list):
        schema = []
        total_rows = 0

    class FakeJob:
        def __init__(self):
            self.errors = None
            self.schema = []
            self.num_dml_affected_rows = 1

        def result(self, *args, **kwargs):
            return _Rows()

    class Client:
        def __init__(self, *args, **kwargs):
            self.project = kwargs.get("project")
            self.location = kwargs.get("location")

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            return cls(**kwargs)

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            return cls(**kwargs)

        def query(self, query, job_config=None, *args, **kwargs):
            params = []
            if job_config is not None:
                for p in list(getattr(job_config, "query_parameters", None) or []):
                    params.append({
                        "name": getattr(p, "name", None),
                        "value": _jsonable(getattr(p, "value", None)),
                    })
            _record(log_path, {"driver": "bigquery", "sql": query, "params": params})
            return FakeJob()

        def close(self):
            pass

    bq.Client = Client
    bq.QueryJobConfig = QueryJobConfig
    bq.ScalarQueryParameter = ScalarQueryParameter
    bq.ArrayQueryParameter = ArrayQueryParameter
    bq.__version__ = "3.0.0"
    cloud.bigquery = bq
    google.cloud = cloud
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bq)


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------


def test_oracledb_receives_numbered_binds(tmp_path, monkeypatch):
    log_path = tmp_path / "calls.jsonl"
    _install_oracledb(monkeypatch, log_path)
    target = TargetConfig(
        profile_name="p", target_name="dev", type="oracle", schema="app",
        database=None, threads=1,
        credentials={"user": "u", "password": "pw", "dsn": "db:1521/svc"},
    )
    with connectors.connect(target) as conn:
        conn.execute(SQL, list(PARAMS))

    inserts = _inserts(_read_log(log_path, "oracledb"))
    assert len(inserts) == 1, inserts
    assert inserts[0]["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"
    assert list(inserts[0]["params"]) == ["x", 2]


def test_bigquery_receives_named_query_parameters(tmp_path, monkeypatch):
    log_path = tmp_path / "calls.jsonl"
    _install_bigquery(monkeypatch, log_path)
    target = TargetConfig(
        profile_name="p", target_name="dev", type="bigquery", schema="ds",
        database="proj", threads=1,
        credentials={"project": "proj", "location": "US", "method": "oauth"},
    )
    with connectors.connect(target) as conn:
        conn.execute(SQL, list(PARAMS))

    inserts = _inserts(_read_log(log_path, "bigquery"))
    assert len(inserts) == 1, inserts
    sql = inserts[0]["sql"]
    assert "@p0, @p1" in sql
    assert sql == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"
    params = inserts[0]["params"]
    assert len(params) == 2
    assert [p["value"] for p in params] == ["x", 2]


def test_databricks_receives_named_markers(tmp_path, monkeypatch):
    log_path = tmp_path / "calls.jsonl"
    _install_databricks(monkeypatch, log_path)
    target = TargetConfig(
        profile_name="p", target_name="dev", type="databricks", schema="s",
        database=None, threads=1,
        credentials={"host": "h.example", "http_path": "/sql/1", "token": "tok"},
    )
    with connectors.connect(target) as conn:
        conn.execute(SQL, list(PARAMS))

    inserts = _inserts(_read_log(log_path, "databricks"))
    assert len(inserts) == 1, inserts
    assert inserts[0]["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"
    assert inserts[0]["params"] == {"p0": "x", "p1": 2}