# hotdocs-criterion: sha256:eb8cd6f2933fd8f888d3e6802d2e475a1699681ebef69f6cbfb6ed3b31f650fb
import dataclasses
import importlib.machinery
import json
import sys
import types

import pytest

import connectors


SQL_IN = "INSERT INTO t VALUES (?, ?, 'a?b')"
PARAMS_IN = ["x", 2]


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _record(log_path, entry):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=repr) + "\n")


def _read_log(log_path):
    try:
        with open(log_path, "r", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    except FileNotFoundError:
        return []


def _module(name, package=False):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=package)
    if package:
        mod.__path__ = []
    return mod


def _plain(value):
    if isinstance(value, tuple):
        return list(value)
    return value


class _FakeCursor:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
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
        if isinstance(params, dict):
            params = dict(params)
        elif params is not None:
            params = list(params)
        _record(self._log_path, {"driver": self._driver, "sql": sql, "params": params})
        self.description = None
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


class _FakeDbapiConnection:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
        self.autocommit = False

    def cursor(self, *args, **kwargs):
        return _FakeCursor(self._log_path, self._driver)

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


def _install_oracledb(monkeypatch, log_path):
    mod = _module("oracledb")

    def connect(*args, **kwargs):
        return _FakeDbapiConnection(log_path, "oracledb")

    mod.connect = connect
    mod.DatabaseError = type("DatabaseError", (Exception,), {})
    mod.Error = mod.DatabaseError
    monkeypatch.setitem(sys.modules, "oracledb", mod)


def _install_databricks(monkeypatch, log_path):
    pkg = _module("databricks", package=True)
    sql = _module("databricks.sql", package=True)

    def connect(*args, **kwargs):
        return _FakeDbapiConnection(log_path, "databricks")

    sql.connect = connect
    sql.Error = type("Error", (Exception,), {})
    sql.DatabaseError = sql.Error
    pkg.sql = sql
    monkeypatch.setitem(sys.modules, "databricks", pkg)
    monkeypatch.setitem(sys.modules, "databricks.sql", sql)


def _install_bigquery(monkeypatch, log_path):
    google = _module("google", package=True)
    cloud = _module("google.cloud", package=True)
    bq = _module("google.cloud.bigquery", package=True)

    class ScalarQueryParameter:
        def __init__(self, *args, **kwargs):
            names = ["name", "type_", "value"]
            data = dict(zip(names, args))
            data.update(kwargs)
            if "type" in data and "type_" not in data:
                data["type_"] = data["type"]
            self.name = data.get("name")
            self.type_ = data.get("type_")
            self.value = data.get("value")

    class ArrayQueryParameter(ScalarQueryParameter):
        pass

    class QueryJobConfig:
        def __init__(self, *args, **kwargs):
            self.query_parameters = []
            for key, value in kwargs.items():
                setattr(self, key, value)

    class _Rows:
        def __init__(self):
            self.schema = []
            self.total_rows = 0

        def __iter__(self):
            return iter([])

    class _Job:
        def __init__(self):
            self.schema = []

        def result(self, *args, **kwargs):
            return _Rows()

    def _params_of(job_config):
        params = getattr(job_config, "query_parameters", None) if job_config is not None else None
        out = []
        for p in list(params or []):
            out.append({"name": getattr(p, "name", None), "value": getattr(p, "value", None)})
        return out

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

        def query(self, sql, *args, **kwargs):
            job_config = kwargs.get("job_config", args[0] if args else None)
            _record(log_path, {"driver": "bigquery", "sql": sql, "params": _params_of(job_config)})
            return _Job()

        def query_and_wait(self, sql, *args, **kwargs):
            job_config = kwargs.get("job_config", args[0] if args else None)
            _record(log_path, {"driver": "bigquery", "sql": sql, "params": _params_of(job_config)})
            return _Rows()

        def close(self):
            pass

    bq.Client = Client
    bq.QueryJobConfig = QueryJobConfig
    bq.ScalarQueryParameter = ScalarQueryParameter
    bq.ArrayQueryParameter = ArrayQueryParameter
    cloud.bigquery = bq
    google.cloud = cloud
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bq)


def _target(adapter, database, credentials):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter,
        schema="s",
        database=database,
        threads=4,
        credentials=credentials,
    )


def _run(target, repo_root):
    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        conn.execute(SQL_IN, list(PARAMS_IN))
    finally:
        conn.close()


def test_oracledb_numbered_placeholders(tmp_path, monkeypatch):
    log_path = tmp_path / "driver.log"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    _install_oracledb(monkeypatch, str(log_path))
    target = _target("oracle", None, {"user": "u", "password": "pw", "dsn": "h:1521/svc"})
    _run(target, repo_root)

    entries = [e for e in _read_log(str(log_path)) if e["driver"] == "oracledb"]
    matching = [e for e in entries if e["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"]
    assert matching, entries
    assert _plain(matching[-1]["params"]) == ["x", 2]


def test_bigquery_named_query_parameters(tmp_path, monkeypatch):
    log_path = tmp_path / "driver.log"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    _install_bigquery(monkeypatch, str(log_path))
    target = _target("bigquery", "proj", {"project": "proj", "method": "oauth"})
    _run(target, repo_root)

    entries = [e for e in _read_log(str(log_path)) if e["driver"] == "bigquery"]
    matching = [e for e in entries if e["sql"] == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"]
    assert matching, entries
    params = matching[-1]["params"]
    assert len(params) == 2
    assert [p["name"] for p in params] == ["p0", "p1"]
    assert [p["value"] for p in params] == ["x", 2]


def test_databricks_named_markers(tmp_path, monkeypatch):
    log_path = tmp_path / "driver.log"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    _install_databricks(monkeypatch, str(log_path))
    target = _target(
        "databricks", None, {"host": "h.example", "http_path": "/sql/1", "token": "tok"}
    )
    _run(target, repo_root)

    entries = [e for e in _read_log(str(log_path)) if e["driver"] == "databricks"]
    matching = [e for e in entries if e["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"]
    assert matching, entries
    assert matching[-1]["params"] == {"p0": "x", "p1": 2}