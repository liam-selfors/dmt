# hotdocs-criterion: sha256:c19049e051abae49b8928dcaae42f8041b4b686e4526a4da534322248cc9a6f6
import dataclasses
import json
import sys
import types

import pytest

import connectors


SQL = "INSERT INTO t VALUES (?, ?, 'a?b')"
PARAMS = ["x", 2]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)


def _jsonable(value):
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _append(log_path, record):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _read(log_path, driver):
    out = []
    try:
        with open(log_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rec = json.loads(line)
                    if rec.get("driver") == driver:
                        out.append(rec)
    except FileNotFoundError:
        pass
    return out


def _make_dbapi_module(name, driver, log_path):
    class FakeCursor:
        def __init__(self):
            self.description = None
            self.rowcount = -1

        def execute(self, sql, *args, **kwargs):
            if args:
                params = args[0]
            elif "parameters" in kwargs:
                params = kwargs["parameters"]
            elif "params" in kwargs:
                params = kwargs["params"]
            else:
                params = None
            _append(log_path, {"driver": driver, "kind": "execute",
                               "sql": sql, "params": _jsonable(params)})
            return self

        def fetchall(self):
            return []

        def fetchone(self):
            return None

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()
            return False

    class FakeConnection:
        def __init__(self):
            self.autocommit = False
            self.call_timeout = 0

        def cursor(self, *args, **kwargs):
            return FakeCursor()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    def connect(*args, **kwargs):
        _append(log_path, {"driver": driver, "kind": "connect"})
        return FakeConnection()

    mod = types.ModuleType(name)
    mod.connect = connect
    mod.FakeCursor = FakeCursor
    mod.FakeConnection = FakeConnection
    return mod


def _make_bigquery_module(log_path):
    class ScalarQueryParameter:
        def __init__(self, *args, **kwargs):
            self.name = args[0] if len(args) > 0 else kwargs.get("name")
            self.type_ = args[1] if len(args) > 1 else kwargs.get("type_")
            self.value = args[2] if len(args) > 2 else kwargs.get("value")

    class ArrayQueryParameter(ScalarQueryParameter):
        pass

    class QueryJobConfig:
        def __init__(self, *args, **kwargs):
            self.query_parameters = []
            for k, v in kwargs.items():
                setattr(self, k, v)

    class RowIterator:
        schema = []
        total_rows = 0

        def __iter__(self):
            return iter([])

    class QueryJob:
        def result(self, *args, **kwargs):
            return RowIterator()

    class Client:
        def __init__(self, *args, **kwargs):
            _append(log_path, {"driver": "bigquery", "kind": "connect"})

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            return cls(**kwargs)

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            return cls(**kwargs)

        def query(self, sql, *args, **kwargs):
            config = kwargs.get("job_config")
            if config is None and args:
                config = args[0]
            qps = list(getattr(config, "query_parameters", None) or []) if config is not None else []
            _append(log_path, {
                "driver": "bigquery", "kind": "execute", "sql": sql,
                "params": [[getattr(p, "name", None), _jsonable(getattr(p, "value", None))]
                           for p in qps],
            })
            return QueryJob()

        def close(self):
            pass

    mod = types.ModuleType("google.cloud.bigquery")
    mod.Client = Client
    mod.QueryJobConfig = QueryJobConfig
    mod.ScalarQueryParameter = ScalarQueryParameter
    mod.ArrayQueryParameter = ArrayQueryParameter
    return mod


@pytest.fixture
def fake_drivers(tmp_path, monkeypatch):
    log_path = str(tmp_path / "driver_calls.log")

    oracledb = _make_dbapi_module("oracledb", "oracledb", log_path)
    monkeypatch.setitem(sys.modules, "oracledb", oracledb)

    databricks = types.ModuleType("databricks")
    databricks.__path__ = []
    dbsql = _make_dbapi_module("databricks.sql", "databricks", log_path)
    databricks.sql = dbsql
    monkeypatch.setitem(sys.modules, "databricks", databricks)
    monkeypatch.setitem(sys.modules, "databricks.sql", dbsql)

    google = types.ModuleType("google")
    google.__path__ = []
    cloud = types.ModuleType("google.cloud")
    cloud.__path__ = []
    bigquery = _make_bigquery_module(log_path)
    google.cloud = cloud
    cloud.bigquery = bigquery
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bigquery)

    return log_path


def _insert_calls(log_path, driver):
    return [r for r in _read(log_path, driver)
            if r.get("kind") == "execute" and str(r.get("sql", "")).lstrip().upper().startswith("INSERT")]


def _run(target):
    conn = connectors.connect(target)
    try:
        conn.execute(SQL, list(PARAMS))
    finally:
        conn.close()


def test_oracledb_numbered_placeholders(fake_drivers):
    target = TargetConfig("p", "dev", "oracle", "s", None, 4,
                          {"user": "u", "password": "pw", "dsn": "db:1521/svc"})
    _run(target)
    calls = _insert_calls(fake_drivers, "oracledb")
    assert len(calls) == 1
    assert calls[0]["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"
    assert calls[0]["params"] == ["x", 2]


def test_bigquery_named_query_parameters(fake_drivers):
    target = TargetConfig("p", "dev", "bigquery", "s", "proj", 4,
                          {"project": "proj", "location": "US", "method": "oauth"})
    _run(target)
    calls = _insert_calls(fake_drivers, "bigquery")
    assert len(calls) == 1
    assert calls[0]["sql"] == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"
    params = calls[0]["params"]
    assert len(params) == 2
    assert params[0] == ["p0", "x"]
    assert params[1] == ["p1", 2]


def test_databricks_named_markers(fake_drivers):
    target = TargetConfig("p", "dev", "databricks", "s", "cat", 4,
                          {"host": "h.example", "http_path": "/sql/1.0/x",
                           "token": "tok", "catalog": "cat"})
    _run(target)
    calls = _insert_calls(fake_drivers, "databricks")
    assert len(calls) == 1
    assert calls[0]["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"
    assert calls[0]["params"] == {"p0": "x", "p1": 2}