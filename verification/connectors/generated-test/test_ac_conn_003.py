# hotdocs-criterion: sha256:c46eb8bf41d7594f4bf466d67a248f8a2aafc069a41b75b689bf57148665b5ab
import importlib.machinery
import importlib.util
import json
import sys
import types
from pathlib import Path

import connectors


SQL = "INSERT INTO t VALUES (?, ?, 'a?b')"
PARAMS = ["x", 2]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _log(log_path, record):
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_jsonable(record)) + "\n")


def _read_log(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _new_module(name, package=False):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=package)
    if package:
        mod.__path__ = []
    return mod


def _make_target(type_, database, credentials):
    gen = next((p for p in Path(connectors.__file__).resolve().parents if p.name == "gen"), None)
    TargetConfig = None
    if gen is not None:
        base = gen / "project-config"
        flat = base / "project_config.py"
        pkg = base / "project_config" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is not None:
            existing = sys.modules.get("project_config")
            if existing is not None and getattr(existing, "__file__", None) and \
                    Path(existing.__file__).resolve() == path.resolve():
                mod = existing
            else:
                mod = load_module(str(path), "project_config")
            TargetConfig = getattr(mod, "TargetConfig", None)
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type=type_,
        schema="s",
        database=database,
        threads=4,
        credentials=credentials,
    )
    if TargetConfig is not None:
        return TargetConfig(**kwargs)
    return types.SimpleNamespace(**kwargs)


class _FakeCursorBase:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
        self.description = None
        self.rowcount = 0

    def execute(self, sql, *args, **kwargs):
        params = None
        if args:
            params = args[0]
        elif "parameters" in kwargs:
            params = kwargs["parameters"]
        elif "params" in kwargs:
            params = kwargs["params"]
        elif kwargs:
            params = dict(kwargs)
        if isinstance(params, tuple):
            params = list(params)
        _log(self._log_path, {"driver": self._driver, "call": "execute", "sql": sql, "params": params})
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


class _FakeConnBase:
    def __init__(self, log_path, driver):
        self._log_path = log_path
        self._driver = driver
        self.autocommit = False

    def cursor(self, *args, **kwargs):
        return _FakeCursorBase(self._log_path, self._driver)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _install_oracledb(monkeypatch, log_path):
    mod = _new_module("oracledb")

    def connect(*args, **kwargs):
        _log(log_path, {"driver": "oracledb", "call": "connect", "kwargs": kwargs})
        return _FakeConnBase(log_path, "oracledb")

    mod.connect = connect
    monkeypatch.setitem(sys.modules, "oracledb", mod)


def _install_databricks(monkeypatch, log_path):
    pkg = _new_module("databricks", package=True)
    sql_mod = _new_module("databricks.sql")

    def connect(*args, **kwargs):
        _log(log_path, {"driver": "databricks", "call": "connect", "kwargs": kwargs})
        return _FakeConnBase(log_path, "databricks")

    sql_mod.connect = connect
    pkg.sql = sql_mod
    monkeypatch.setitem(sys.modules, "databricks", pkg)
    monkeypatch.setitem(sys.modules, "databricks.sql", sql_mod)


def _install_bigquery(monkeypatch, log_path):
    google = _new_module("google", package=True)
    cloud = _new_module("google.cloud", package=True)
    bq = _new_module("google.cloud.bigquery")

    class ScalarQueryParameter:
        def __init__(self, name, type_, value, *args, **kwargs):
            self.name = name
            self.type_ = type_
            self.value = value

    class ArrayQueryParameter:
        def __init__(self, name, array_type, values, *args, **kwargs):
            self.name = name
            self.array_type = array_type
            self.values = values
            self.value = values

    class QueryJobConfig:
        def __init__(self, *args, **kwargs):
            self.query_parameters = []
            for k, v in kwargs.items():
                setattr(self, k, v)

    class _RowIterator:
        def __init__(self):
            self.schema = []
            self.total_rows = 0

        def __iter__(self):
            return iter([])

    class _Job:
        def __init__(self):
            self.schema = []

        def result(self, *args, **kwargs):
            return _RowIterator()

    class Client:
        def __init__(self, *args, **kwargs):
            _log(log_path, {"driver": "bigquery", "call": "connect", "kwargs": kwargs})
            self.project = kwargs.get("project")
            self.location = kwargs.get("location")

        @classmethod
        def from_service_account_json(cls, keyfile, *args, **kwargs):
            return cls(**kwargs)

        @classmethod
        def from_service_account_info(cls, info, *args, **kwargs):
            return cls(**kwargs)

        def query(self, sql, *args, **kwargs):
            job_config = kwargs.get("job_config")
            if job_config is None and args:
                job_config = args[0]
            qp = list(getattr(job_config, "query_parameters", None) or []) if job_config is not None else []
            names = [getattr(p, "name", None) for p in qp]
            values = [getattr(p, "value", None) for p in qp]
            _log(log_path, {"driver": "bigquery", "call": "execute", "sql": sql,
                            "param_names": names, "param_values": values,
                            "param_count": len(qp)})
            return _Job()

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


def _executes(log_path, driver):
    return [r for r in _read_log(log_path)
            if r.get("driver") == driver and r.get("call") == "execute"
            and str(r.get("sql", "")).lstrip().upper().startswith("INSERT")]


def test_ac_conn_003_placeholder_translation(tmp_path, monkeypatch):
    log_path = str(tmp_path / "driver_calls.log")
    _install_oracledb(monkeypatch, log_path)
    _install_bigquery(monkeypatch, log_path)
    _install_databricks(monkeypatch, log_path)

    # Oracle
    target = _make_target("oracle", None, {"user": "u", "password": "pw-oracle-secret", "dsn": "db:1521/svc"})
    conn = connectors.connect(target)
    try:
        conn.execute(SQL, list(PARAMS))
    finally:
        conn.close()
    recs = _executes(log_path, "oracledb")
    assert len(recs) == 1, _read_log(log_path)
    assert recs[0]["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"
    assert list(recs[0]["params"]) == ["x", 2]

    # BigQuery
    target = _make_target("bigquery", "proj", {"project": "proj", "location": "US", "method": "oauth"})
    conn = connectors.connect(target)
    try:
        conn.execute(SQL, list(PARAMS))
    finally:
        conn.close()
    recs = _executes(log_path, "bigquery")
    assert len(recs) == 1, _read_log(log_path)
    assert recs[0]["sql"] == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"
    assert recs[0]["param_count"] == 2
    assert recs[0]["param_names"] == ["p0", "p1"]
    assert recs[0]["param_values"] == ["x", 2]

    # Databricks
    target = _make_target("databricks", "cat", {"host": "h.example", "http_path": "/sql/1",
                                                "token": "tok-secret", "catalog": "cat"})
    conn = connectors.connect(target)
    try:
        conn.execute(SQL, list(PARAMS))
    finally:
        conn.close()
    recs = _executes(log_path, "databricks")
    assert len(recs) == 1, _read_log(log_path)
    assert recs[0]["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"
    assert recs[0]["params"] == {"p0": "x", "p1": 2}