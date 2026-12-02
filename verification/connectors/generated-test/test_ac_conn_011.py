# hotdocs-criterion: sha256:0fea05abddfc5a8d49a7f47550d81f88255ff01f9d8fe22938ce4bda66a1e65b
import json
import sys
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import pytest

import connectors


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict = dc_field(default_factory=dict)


def make_target(adapter, credentials, database="db1"):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------- fake drivers


class RecordingCursor:
    def __init__(self, conn):
        self._conn = conn
        self.description = None

    def execute(self, sql, params=None):
        self._conn.statements.append(sql)
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        pass


class RecordingConnection:
    def __init__(self):
        self.statements = []
        self.description = None

    def execute(self, sql, params=None):
        self.statements.append(sql)
        return self

    def cursor(self):
        return RecordingCursor(self)

    def fetchall(self):
        return []

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class SnowflakeRecordingConnection(RecordingConnection):
    def autocommit(self, value):
        self.autocommit_value = value


class Driver:
    def __init__(self, conn_cls=RecordingConnection):
        self.calls = []
        self.conns = []
        self._conn_cls = conn_cls

    def connect(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        conn = self._conn_cls()
        self.conns.append(conn)
        return conn


def install_module(monkeypatch, name, driver):
    mod = types.ModuleType(name)
    mod.connect = driver.connect
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


@pytest.fixture
def env(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "events.log"
    log_path.write_text("")
    dep = repo_root / "gen" / "dmt-logging"
    dep.mkdir(parents=True)
    src = (
        "import json\n"
        "_LOG = " + repr(str(log_path)) + "\n"
        "_SECRETS = []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    with open(_LOG, 'a') as f:\n"
        "        f.write(json.dumps({'level': level, 'event': event, 'msg': msg}, default=str) + '\\n')\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _SECRETS.append(value)\n"
        "\n"
        "def redact(text):\n"
        "    for s in _SECRETS:\n"
        "        text = text.replace(s, '****')\n"
        "    return text\n"
        "\n"
        "def invocation_id():\n"
        "    return 'test-invocation'\n"
        "\n"
        "def reset():\n"
        "    del _SECRETS[:]\n"
    )
    (dep / "dmt_logging.py").write_text(src)
    monkeypatch.delitem(sys.modules, "dmt_logging", raising=False)
    return {"repo_root": str(repo_root), "log_path": log_path}


def events(env):
    out = []
    for line in env["log_path"].read_text().splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def assert_unsupported_warning(env, message):
    matches = [
        e for e in events(env)
        if e["event"] == "connect.timeout_unsupported" and e["msg"] == message
    ]
    assert matches, events(env)
    assert all(e["level"] in ("warn", "warning") for e in matches)


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


# ---------------------------------------------------------------- tests


def test_postgres_applies_both_timeouts(env, monkeypatch):
    driver = Driver()
    install_module(monkeypatch, "psycopg", driver)
    target = make_target("postgres", {"host": "h", "lock_timeout": 5, "statement_timeout": 1.5})
    conn = connectors.connect(target, repo_root=env["repo_root"])
    assert len(driver.conns) == 1
    assert driver.conns[0].statements == [
        "SET lock_timeout = 5000",
        "SET statement_timeout = 1500",
    ]
    close_quietly(conn)


def test_snowflake_session_parameters(env, monkeypatch):
    driver = Driver(SnowflakeRecordingConnection)
    pkg = types.ModuleType("snowflake")
    pkg.__path__ = []
    sub = types.ModuleType("snowflake.connector")
    sub.connect = driver.connect
    pkg.connector = sub
    monkeypatch.setitem(sys.modules, "snowflake", pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", sub)
    target = make_target(
        "snowflake",
        {"account": "a", "user": "u", "password": "p", "lock_timeout": 2.5, "statement_timeout": 60},
    )
    conn = connectors.connect(target, repo_root=env["repo_root"])
    assert len(driver.calls) == 1
    _, kwargs = driver.calls[0]
    params = kwargs["session_parameters"]
    assert params == {"QUERY_TAG": "dmt", "LOCK_TIMEOUT": 3, "STATEMENT_TIMEOUT_IN_SECONDS": 60}
    assert list(params.keys())[0] == "QUERY_TAG"
    close_quietly(conn)


def test_sqlserver_lock_and_statement_timeout(env, monkeypatch):
    driver = Driver()
    install_module(monkeypatch, "pyodbc", driver)
    target = make_target(
        "sqlserver",
        {"server": "s", "user": "u", "password": "p", "lock_timeout": 1, "statement_timeout": 30.2},
    )
    conn = connectors.connect(target, repo_root=env["repo_root"])
    assert len(driver.conns) == 1
    raw = driver.conns[0]
    assert raw.statements == ["SET LOCK_TIMEOUT 1000"]
    assert raw.timeout == 31
    close_quietly(conn)


def test_oracle_lock_and_call_timeout(env, monkeypatch):
    driver = Driver()
    install_module(monkeypatch, "oracledb", driver)
    target = make_target(
        "oracle",
        {"user": "u", "password": "p", "dsn": "d", "lock_timeout": 10, "statement_timeout": 4},
    )
    conn = connectors.connect(target, repo_root=env["repo_root"])
    assert len(driver.conns) == 1
    raw = driver.conns[0]
    assert raw.statements == ["ALTER SESSION SET DDL_LOCK_TIMEOUT = 10"]
    assert raw.call_timeout == 4000
    close_quietly(conn)


def test_redshift_statement_timeout_and_unsupported_lock_warning(env, monkeypatch):
    driver = Driver()
    install_module(monkeypatch, "redshift_connector", driver)
    target = make_target(
        "redshift",
        {"host": "h", "user": "u", "password": "p", "lock_timeout": 5, "statement_timeout": 7},
    )
    conn = connectors.connect(target, repo_root=env["repo_root"])
    assert len(driver.conns) == 1
    assert driver.conns[0].statements == ["SET statement_timeout TO 7000"]
    assert_unsupported_warning(env, "lock_timeout is not supported on redshift; ignored")
    close_quietly(conn)


@pytest.mark.parametrize(
    "credentials, message",
    [
        ({"host": "h", "lock_timeout": 0}, "lock_timeout must be a positive number of seconds"),
        ({"host": "h", "statement_timeout": "5"}, "statement_timeout must be a positive number of seconds"),
        ({"host": "h", "lock_timeout": True}, "lock_timeout must be a positive number of seconds"),
    ],
)
def test_postgres_invalid_timeouts_rejected_before_driver(env, monkeypatch, credentials, message):
    driver = Driver()
    install_module(monkeypatch, "psycopg", driver)
    target = make_target("postgres", credentials)
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target, repo_root=env["repo_root"])
    assert message in str(excinfo.value)
    assert driver.calls == []


def test_duckdb_statement_timeout_unsupported(env):
    pytest.importorskip("duckdb")
    target = make_target("duckdb", {"path": ":memory:", "statement_timeout": 3}, database=None)
    conn = connectors.connect(target, repo_root=env["repo_root"])
    try:
        rows = conn.query("SELECT 1 AS one")
        assert rows == [{"one": 1}]
    finally:
        close_quietly(conn)
    assert_unsupported_warning(env, "statement_timeout is not supported on duckdb; ignored")