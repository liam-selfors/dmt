# hotdocs-criterion: sha256:0fa3e5ba594c7accc8eb5a8866a3a805afd7a11aa5633389da4977499ee1e4c5
import dataclasses
import importlib.util
import json
import sys

import connectors


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


COMMON_SRC = (
    "import json\n"
    "\n"
    "def _log(driver, sql, params):\n"
    "    if isinstance(params, tuple):\n"
    "        params = list(params)\n"
    "    with open(LOG_PATH, 'a') as fh:\n"
    "        fh.write(json.dumps({'driver': driver, 'sql': sql, 'params': params}) + '\\n')\n"
    "\n"
    "class FakeCursor:\n"
    "    def __init__(self, driver):\n"
    "        self.driver = driver\n"
    "        self.description = None\n"
    "        self.rowcount = 0\n"
    "    def execute(self, operation, parameters=None, *args, **kw):\n"
    "        if parameters is None and args:\n"
    "            parameters = args[0]\n"
    "        if parameters is None and kw:\n"
    "            parameters = dict(kw)\n"
    "        _log(self.driver, operation, parameters)\n"
    "        self.description = None\n"
    "        return self\n"
    "    def fetchall(self):\n"
    "        return []\n"
    "    def fetchone(self):\n"
    "        return None\n"
    "    def close(self):\n"
    "        pass\n"
    "    def __enter__(self):\n"
    "        return self\n"
    "    def __exit__(self, *exc):\n"
    "        self.close()\n"
    "        return False\n"
    "\n"
    "class FakeConnection:\n"
    "    def __init__(self, driver):\n"
    "        self.driver = driver\n"
    "        self.autocommit = False\n"
    "    def cursor(self, *args, **kw):\n"
    "        return FakeCursor(self.driver)\n"
    "    def commit(self):\n"
    "        pass\n"
    "    def rollback(self):\n"
    "        pass\n"
    "    def close(self):\n"
    "        pass\n"
    "    def __enter__(self):\n"
    "        return self\n"
    "    def __exit__(self, *exc):\n"
    "        self.close()\n"
    "        return False\n"
)


def _oracledb_src(log_path):
    return (
        "LOG_PATH = " + repr(log_path) + "\n"
        + COMMON_SRC
        + "\n"
        "def connect(*args, **kw):\n"
        "    return FakeConnection('oracledb')\n"
    )


def _databricks_sql_src(log_path):
    return (
        "LOG_PATH = " + repr(log_path) + "\n"
        + COMMON_SRC
        + "\n"
        "def connect(*args, **kw):\n"
        "    return FakeConnection('databricks')\n"
    )


def _bigquery_src(log_path):
    return (
        "import json\n"
        "LOG_PATH = " + repr(log_path) + "\n"
        "\n"
        "class ScalarQueryParameter:\n"
        "    def __init__(self, *args, **kw):\n"
        "        names = ['name', 'type_', 'value']\n"
        "        vals = dict(zip(names, args))\n"
        "        vals.update(kw)\n"
        "        self.name = vals.get('name')\n"
        "        self.type_ = vals.get('type_')\n"
        "        self.value = vals.get('value')\n"
        "\n"
        "class ArrayQueryParameter(ScalarQueryParameter):\n"
        "    def __init__(self, *args, **kw):\n"
        "        names = ['name', 'array_type', 'values']\n"
        "        vals = dict(zip(names, args))\n"
        "        vals.update(kw)\n"
        "        self.name = vals.get('name')\n"
        "        self.type_ = vals.get('array_type')\n"
        "        self.value = vals.get('values')\n"
        "\n"
        "class QueryJobConfig:\n"
        "    def __init__(self, query_parameters=None, **kw):\n"
        "        self.query_parameters = list(query_parameters or [])\n"
        "        for k, v in kw.items():\n"
        "            setattr(self, k, v)\n"
        "\n"
        "class _Result:\n"
        "    def __init__(self):\n"
        "        self.schema = []\n"
        "        self.total_rows = 0\n"
        "    def __iter__(self):\n"
        "        return iter([])\n"
        "\n"
        "class _Job:\n"
        "    def __init__(self):\n"
        "        self.schema = []\n"
        "        self.total_rows = 0\n"
        "        self.num_dml_affected_rows = 0\n"
        "        self.errors = None\n"
        "    def result(self, *args, **kw):\n"
        "        return _Result()\n"
        "\n"
        "def _record(sql, job_config):\n"
        "    params = None\n"
        "    if job_config is not None:\n"
        "        qp = getattr(job_config, 'query_parameters', None)\n"
        "        if qp is not None:\n"
        "            params = [[p.name, p.value] for p in qp]\n"
        "    with open(LOG_PATH, 'a') as fh:\n"
        "        fh.write(json.dumps({'driver': 'bigquery', 'sql': sql, 'params': params}) + '\\n')\n"
        "\n"
        "class Client:\n"
        "    def __init__(self, *args, **kw):\n"
        "        self.project = kw.get('project')\n"
        "        self.location = kw.get('location')\n"
        "    @classmethod\n"
        "    def from_service_account_json(cls, *args, **kw):\n"
        "        return cls(**kw)\n"
        "    @classmethod\n"
        "    def from_service_account_info(cls, *args, **kw):\n"
        "        return cls(**kw)\n"
        "    def query(self, query, job_config=None, *args, **kw):\n"
        "        if job_config is None and args:\n"
        "            job_config = args[0]\n"
        "        _record(query, job_config)\n"
        "        return _Job()\n"
        "    def query_and_wait(self, query, job_config=None, *args, **kw):\n"
        "        if job_config is None and args:\n"
        "            job_config = args[0]\n"
        "        _record(query, job_config)\n"
        "        return _Result()\n"
        "    def close(self):\n"
        "        pass\n"
    )


def _install_fakes(tmp_path, monkeypatch, log_path):
    fakes = tmp_path / "fakes"
    fakes.mkdir()

    for name in ["oracledb", "google", "google.cloud", "google.cloud.bigquery",
                 "databricks", "databricks.sql"]:
        monkeypatch.setitem(sys.modules, name, None)

    (fakes / "oracledb.py").write_text(_oracledb_src(log_path))
    load_module(str(fakes / "oracledb.py"), "oracledb")

    (fakes / "google_pkg.py").write_text("")
    google = load_module(str(fakes / "google_pkg.py"), "google")
    google.__path__ = []
    (fakes / "google_cloud_pkg.py").write_text("")
    cloud = load_module(str(fakes / "google_cloud_pkg.py"), "google.cloud")
    cloud.__path__ = []
    (fakes / "bigquery.py").write_text(_bigquery_src(log_path))
    bigquery = load_module(str(fakes / "bigquery.py"), "google.cloud.bigquery")
    google.cloud = cloud
    cloud.bigquery = bigquery

    (fakes / "databricks_pkg.py").write_text("")
    databricks = load_module(str(fakes / "databricks_pkg.py"), "databricks")
    databricks.__path__ = []
    (fakes / "databricks_sql.py").write_text(_databricks_sql_src(log_path))
    dsql = load_module(str(fakes / "databricks_sql.py"), "databricks.sql")
    databricks.sql = dsql


def _read_log(log_path, driver):
    entries = []
    try:
        with open(log_path) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
    except FileNotFoundError:
        pass
    return [e for e in entries if e["driver"] == driver]


def _find_insert(entries):
    hits = [e for e in entries if "INSERT INTO t" in e["sql"]]
    assert len(hits) == 1, entries
    return hits[0]


SQL = "INSERT INTO t VALUES (?, ?, 'a?b')"


def test_ac_conn_003_placeholder_translation(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = str(tmp_path / "driver_calls.log")
    _install_fakes(tmp_path, monkeypatch, log_path)

    targets = {
        "oracle": TargetConfig(
            profile_name="p", target_name="dev", type="oracle", schema="s",
            database=None, threads=4,
            credentials={"user": "u", "password": "pw", "dsn": "h:1521/svc"},
        ),
        "bigquery": TargetConfig(
            profile_name="p", target_name="dev", type="bigquery", schema="s",
            database="proj", threads=4,
            credentials={"project": "proj", "location": "US", "method": "oauth"},
        ),
        "databricks": TargetConfig(
            profile_name="p", target_name="dev", type="databricks", schema="s",
            database="cat", threads=4,
            credentials={"host": "h.example", "http_path": "/sql/1",
                         "token": "tok", "catalog": "cat"},
        ),
    }

    for adapter, target in targets.items():
        with connectors.connect(target, repo_root=str(repo_root)) as conn:
            assert field(conn, "adapter_type") == adapter
            conn.execute(SQL, ["x", 2])

    ora = _find_insert(_read_log(log_path, "oracledb"))
    assert ora["sql"] == "INSERT INTO t VALUES (:1, :2, 'a?b')"
    assert ora["params"] == ["x", 2]

    bq = _find_insert(_read_log(log_path, "bigquery"))
    assert bq["sql"] == "INSERT INTO t VALUES (@p0, @p1, 'a?b')"
    assert "@p0, @p1" in bq["sql"]
    assert bq["params"] is not None
    assert len(bq["params"]) == 2
    assert [p[1] for p in bq["params"]] == ["x", 2]

    dbx = _find_insert(_read_log(log_path, "databricks"))
    assert dbx["sql"] == "INSERT INTO t VALUES (:p0, :p1, 'a?b')"
    assert dbx["params"] == {"p0": "x", "p1": 2}