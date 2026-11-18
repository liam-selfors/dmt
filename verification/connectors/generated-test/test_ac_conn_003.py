# hotdocs-criterion: sha256:fc23c1860ee5d38ed0813b97c861a75a87445718d2376cb7ab96601da1c8cf9e
import dataclasses
import importlib.machinery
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


# ---------------------------------------------------------------------------
# Generic fake helpers
# ---------------------------------------------------------------------------


class _Anything:
    """Permissive stand-in for any driver attribute the connector may touch."""

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, *args, **kwargs):
        return _Anything()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything()

    def __iter__(self):
        return iter(())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _make_module(name, is_package, attrs, all_exceptions=False):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=is_package)
    if is_package:
        mod.__path__ = []
    cache = {}

    def __getattr__(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        if (
            all_exceptions
            or attr.endswith("Error")
            or attr.endswith("Exception")
            or attr == "Warning"
        ):
            if attr not in cache:
                cache[attr] = type(attr, (Exception,), {})
            return cache[attr]
        return _Anything()

    mod.__getattr__ = __getattr__
    mod.__dict__.update(attrs)
    return mod


def _record(log_path, driver, sql, params):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(
            json.dumps({"driver": driver, "sql": sql, "params": params}, default=repr)
            + "\n"
        )


def _normalize_params(params):
    if isinstance(params, tuple):
        return list(params)
    return params


# ---------------------------------------------------------------------------
# DB-API style fakes (oracledb, databricks.sql)
# ---------------------------------------------------------------------------


class _FakeCursor:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
        self.description = None
        self.rowcount = 0
        self.arraysize = 1

    def execute(self, sql, *args, **kwargs):
        if args:
            params = args[0]
        elif "parameters" in kwargs:
            params = kwargs["parameters"]
        elif "params" in kwargs:
            params = kwargs["params"]
        else:
            params = None
        _record(self._log_path, self._driver, sql, _normalize_params(params))
        return self

    def executemany(self, sql, seq, *args, **kwargs):
        for params in seq:
            _record(self._log_path, self._driver, sql, _normalize_params(params))
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def fetchmany(self, *args, **kwargs):
        return []

    def close(self):
        pass

    def __iter__(self):
        return iter(())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything()


class _FakeConnection:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
        self.autocommit = False

    def cursor(self, *args, **kwargs):
        return _FakeCursor(self._log_path, self._driver)

    def execute(self, sql, *args, **kwargs):
        return self.cursor().execute(sql, *args, **kwargs)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything()


# ---------------------------------------------------------------------------
# BigQuery fakes
# ---------------------------------------------------------------------------


class _FakeQueryParameter:
    def __init__(self, *args, **kwargs):
        data = dict(zip(["name", "type_", "value"], args))
        data.update(kwargs)
        self.name = data.get("name")
        self.type_ = data.get("type_", data.get("type"))
        self.value = data.get("value")


class _FakeJobConfig:
    def __init__(self, *args, **kwargs):
        self.query_parameters = []
        for key, value in kwargs.items():
            setattr(self, key, value)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return None


class _FakeRows:
    total_rows = 0
    schema = []

    def __iter__(self):
        return iter(())

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything()


class _FakeJob:
    errors = None
    schema = []

    def result(self, *args, **kwargs):
        return _FakeRows()

    def done(self, *args, **kwargs):
        return True

    def __iter__(self):
        return iter(())

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything()


def _bq_params(job_config):
    raw = getattr(job_config, "query_parameters", None) if job_config is not None else None
    out = []
    for p in raw or []:
        out.append({"name": getattr(p, "name", None), "value": getattr(p, "value", None)})
    return out


def _make_bq_client(log_path):
    class _FakeClient:
        def __init__(self, *args, **kwargs):
            self.project = kwargs.get("project")
            self.location = kwargs.get("location")

        def query(self, sql, job_config=None, *args, **kwargs):
            _record(log_path, "bigquery", sql, _bq_params(job_config))
            return _FakeJob()

        def query_and_wait(self, sql, job_config=None, *args, **kwargs):
            _record(log_path, "bigquery", sql, _bq_params(job_config))
            return _FakeRows()

        def close(self):
            pass

        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            return _Anything()

    return _FakeClient


# ---------------------------------------------------------------------------
# Installation of all fake driver modules
# ---------------------------------------------------------------------------


def _install_fakes(monkeypatch, log_path):
    def _connect_factory(driver):
        def connect(*args, **kwargs):
            return _FakeConnection(log_path, driver)

        return connect

    oracledb = _make_module(
        "oracledb",
        False,
        {
            "connect": _connect_factory("oracle"),
            "makedsn": lambda *a, **k: "localhost:1521/XEPDB1",
            "paramstyle": "numeric",
        },
    )

    databricks = _make_module("databricks", True, {})
    databricks_sql = _make_module(
        "databricks.sql",
        True,
        {"connect": _connect_factory("databricks"), "paramstyle": "named"},
    )
    databricks.sql = databricks_sql

    google = _make_module("google", True, {})
    google_cloud = _make_module("google.cloud", True, {})
    bigquery = _make_module(
        "google.cloud.bigquery",
        True,
        {
            "Client": _make_bq_client(log_path),
            "QueryJobConfig": _FakeJobConfig,
            "ScalarQueryParameter": _FakeQueryParameter,
            "ArrayQueryParameter": _FakeQueryParameter,
        },
    )
    google_auth = _make_module(
        "google.auth", True, {"default": lambda *a, **k: (_Anything(), "proj")}
    )
    google_auth_exceptions = _make_module(
        "google.auth.exceptions", False, {}, all_exceptions=True
    )
    google_auth.exceptions = google_auth_exceptions
    google_oauth2 = _make_module("google.oauth2", True, {})
    google_oauth2_sa = _make_module("google.oauth2.service_account", False, {})
    google_oauth2.service_account = google_oauth2_sa
    google_api_core = _make_module("google.api_core", True, {})
    google_api_core_exc = _make_module(
        "google.api_core.exceptions", False, {}, all_exceptions=True
    )
    google_api_core.exceptions = google_api_core_exc
    google.cloud = google_cloud
    google.auth = google_auth
    google.oauth2 = google_oauth2
    google.api_core = google_api_core
    google_cloud.bigquery = bigquery

    modules = {
        "oracledb": oracledb,
        "databricks": databricks,
        "databricks.sql": databricks_sql,
        "google": google,
        "google.cloud": google_cloud,
        "google.cloud.bigquery": bigquery,
        "google.auth": google_auth,
        "google.auth.exceptions": google_auth_exceptions,
        "google.oauth2": google_oauth2,
        "google.oauth2.service_account": google_oauth2_sa,
        "google.api_core": google_api_core,
        "google.api_core.exceptions": google_api_core_exc,
    }
    for name, mod in modules.items():
        monkeypatch.setitem(sys.modules, name, mod)


def _run_insert(adapter, schema, database, credentials, tmp_path, monkeypatch):
    log_path = tmp_path / "driver_calls.jsonl"
    _install_fakes(monkeypatch, str(log_path))
    target = TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter,
        schema=schema,
        database=database,
        threads=4,
        credentials=credentials,
    )
    conn = connectors.connect(target, repo_root=str(tmp_path))
    with conn:
        conn.execute(SQL, list(PARAMS))
    assert log_path.is_file(), "fake driver never received any SQL"
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    inserts = [c for c in calls if "INSERT INTO t" in c["sql"]]
    assert len(inserts) == 1, calls
    return inserts[0]


def test_oracledb_receives_numeric_placeholders(tmp_path, monkeypatch):
    call = _run_insert(
        "oracle",
        "SCOTT",
        None,
        {"user": "scott", "password": "tiger", "dsn": "localhost:1521/XEPDB1"},
        tmp_path,
        monkeypatch,
    )
    assert call["driver"] == "oracle"
    assert call["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"
    assert call["params"] == ["x", 2]


def test_bigquery_receives_named_query_parameters(tmp_path, monkeypatch):
    call = _run_insert(
        "bigquery",
        "analytics",
        "proj",
        {"project": "proj", "location": "US", "method": "oauth"},
        tmp_path,
        monkeypatch,
    )
    assert call["driver"] == "bigquery"
    assert call["sql"] == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"
    params = call["params"]
    assert len(params) == 2
    assert [p["name"] for p in params] == ["p0", "p1"]
    assert [p["value"] for p in params] == ["x", 2]


def test_databricks_receives_named_colon_placeholders(tmp_path, monkeypatch):
    call = _run_insert(
        "databricks",
        "default",
        "main",
        {"host": "dbc.example.com", "http_path": "/sql/1.0/warehouses/abc", "token": "tok", "catalog": "main"},
        tmp_path,
        monkeypatch,
    )
    assert call["driver"] == "databricks"
    assert call["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"
    assert call["params"] == {"p0": "x", "p1": 2}