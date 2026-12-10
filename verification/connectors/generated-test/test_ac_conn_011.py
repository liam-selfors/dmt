# hotdocs-criterion: sha256:2e7122b3359aa8ab4cff3bae96c2e30ca90545218df390f30d7e374193ea4783
import importlib.machinery
import json
import sys
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class FakeTargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict = dc_field(default_factory=dict)


def make_target(adapter_type, credentials, database="db1"):
    return FakeTargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


class Recorder:
    def __init__(self):
        self.statements = []
        self.connect_calls = []
        self.raws = []


class FakeCursor:
    def __init__(self, recorder):
        self._recorder = recorder
        self.description = None
        self.rowcount = -1

    def execute(self, sql, params=None, *args, **kwargs):
        self._recorder.statements.append(sql)
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeRawConnection:
    def __init__(self, recorder):
        self._recorder = recorder
        self.description = None

    def execute(self, sql, params=None, *args, **kwargs):
        self._recorder.statements.append(sql)
        return FakeCursor(self._recorder)

    def cursor(self, *args, **kwargs):
        return FakeCursor(self._recorder)

    def fetchall(self):
        return []

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None


class FakeSnowflakeConnection(FakeRawConnection):
    def autocommit(self, value):
        self.autocommit_calls = getattr(self, "autocommit_calls", []) + [value]
        return None


def make_module(name, is_package=False):
    module = types.ModuleType(name)
    spec = importlib.machinery.ModuleSpec(name, None, is_package=is_package)
    if is_package:
        spec.submodule_search_locations = []
        module.__path__ = []
    module.__spec__ = spec
    return module


def make_connect(recorder, raw_cls=FakeRawConnection):
    def connect(*args, **kwargs):
        recorder.connect_calls.append((args, kwargs))
        raw = raw_cls(recorder)
        recorder.raws.append(raw)
        return raw
    return connect


def install_driver(monkeypatch, adapter, recorder):
    if adapter == "postgres":
        mod = make_module("psycopg")
        mod.connect = make_connect(recorder)
        monkeypatch.setitem(sys.modules, "psycopg", mod)
    elif adapter == "redshift":
        mod = make_module("redshift_connector")
        mod.connect = make_connect(recorder)
        monkeypatch.setitem(sys.modules, "redshift_connector", mod)
    elif adapter == "snowflake":
        pkg = make_module("snowflake", is_package=True)
        sub = make_module("snowflake.connector")
        sub.connect = make_connect(recorder, FakeSnowflakeConnection)
        pkg.connector = sub
        monkeypatch.setitem(sys.modules, "snowflake", pkg)
        monkeypatch.setitem(sys.modules, "snowflake.connector", sub)
    elif adapter == "sqlserver":
        mod = make_module("pyodbc")
        mod.connect = make_connect(recorder)
        monkeypatch.setitem(sys.modules, "pyodbc", mod)
    elif adapter == "oracle":
        mod = make_module("oracledb")
        mod.connect = make_connect(recorder)
        monkeypatch.setitem(sys.modules, "oracledb", mod)
    else:
        raise AssertionError("unknown adapter " + adapter)


@pytest.fixture
def repo_root(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    log_dir = root / "gen" / "dmt-logging"
    log_dir.mkdir(parents=True)
    events_path = tmp_path / "events.jsonl"
    src = (
        "import json\n"
        "LOG_PATH = " + repr(str(events_path)) + "\n"
        "_STATE = {'id': 'fake-invocation-id'}\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    record = {'level': level, 'event': event, 'msg': msg, 'fields': fields}\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(record, default=repr) + '\\n')\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    return text\n"
        "\n"
        "def invocation_id():\n"
        "    return _STATE['id']\n"
        "\n"
        "def reset():\n"
        "    return None\n"
    )
    (log_dir / "dmt_logging.py").write_text(src, encoding="utf-8")
    monkeypatch.delitem(sys.modules, "dmt_logging", raising=False)
    return root, events_path


def read_events(events_path):
    if not events_path.exists():
        return []
    out = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def assert_unsupported_warning(events_path, message):
    events = read_events(events_path)
    matches = [
        e for e in events
        if e["event"] == "connect.timeout_unsupported" and e["msg"] == message
    ]
    assert matches, "no connect.timeout_unsupported event with message %r in %r" % (message, events)
    assert all(e["level"] in ("warn", "warning") for e in matches)


def safe_close(conn):
    try:
        conn.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_postgres_lock_and_statement_timeouts(monkeypatch, repo_root):
    root, _ = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "postgres", rec)
    target = make_target("postgres", {"host": "h", "lock_timeout": 5, "statement_timeout": 1.5})
    conn = connectors.connect(target, repo_root=str(root))
    assert len(rec.connect_calls) == 1
    assert rec.statements == ["SET lock_timeout = 5000", "SET statement_timeout = 1500"]
    safe_close(conn)


def test_snowflake_session_parameters(monkeypatch, repo_root):
    root, _ = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "snowflake", rec)
    target = make_target(
        "snowflake",
        {"account": "a", "user": "u", "password": "p", "lock_timeout": 2.5, "statement_timeout": 60},
    )
    conn = connectors.connect(target, repo_root=str(root))
    assert len(rec.connect_calls) == 1
    _, kwargs = rec.connect_calls[0]
    expected = {"QUERY_TAG": "dmt", "LOCK_TIMEOUT": 3, "STATEMENT_TIMEOUT_IN_SECONDS": 60}
    params = kwargs["session_parameters"]
    assert dict(params) == expected
    assert list(params.keys()) == ["QUERY_TAG", "LOCK_TIMEOUT", "STATEMENT_TIMEOUT_IN_SECONDS"]
    safe_close(conn)


def test_sqlserver_lock_timeout_and_raw_timeout(monkeypatch, repo_root):
    root, _ = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "sqlserver", rec)
    target = make_target(
        "sqlserver",
        {"server": "s", "user": "u", "password": "p", "lock_timeout": 1, "statement_timeout": 30.2},
    )
    conn = connectors.connect(target, repo_root=str(root))
    assert len(rec.raws) == 1
    assert rec.statements == ["SET LOCK_TIMEOUT 1000"]
    assert rec.raws[0].timeout == 31
    safe_close(conn)


def test_oracle_ddl_lock_timeout_and_call_timeout(monkeypatch, repo_root):
    root, _ = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "oracle", rec)
    target = make_target(
        "oracle",
        {"user": "u", "password": "p", "dsn": "d", "lock_timeout": 10, "statement_timeout": 4},
    )
    conn = connectors.connect(target, repo_root=str(root))
    assert len(rec.raws) == 1
    assert rec.statements == ["ALTER SESSION SET DDL_LOCK_TIMEOUT = 10"]
    assert rec.raws[0].call_timeout == 4000
    safe_close(conn)


def test_redshift_statement_timeout_and_lock_unsupported(monkeypatch, repo_root):
    root, events_path = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "redshift", rec)
    target = make_target(
        "redshift",
        {"host": "h", "user": "u", "password": "p", "lock_timeout": 5, "statement_timeout": 7},
    )
    conn = connectors.connect(target, repo_root=str(root))
    assert rec.statements == ["SET statement_timeout TO 7000"]
    assert_unsupported_warning(events_path, "lock_timeout is not supported on redshift; ignored")
    safe_close(conn)


@pytest.mark.parametrize(
    "credentials, expected",
    [
        ({"host": "h", "lock_timeout": 0}, "lock_timeout must be a positive number of seconds"),
        ({"host": "h", "statement_timeout": "5"}, "statement_timeout must be a positive number of seconds"),
        ({"host": "h", "lock_timeout": True}, "lock_timeout must be a positive number of seconds"),
    ],
)
def test_postgres_invalid_timeouts_rejected_before_driver(monkeypatch, repo_root, credentials, expected):
    root, _ = repo_root
    rec = Recorder()
    install_driver(monkeypatch, "postgres", rec)
    target = make_target("postgres", credentials)
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target, repo_root=str(root))
    exc = excinfo.value
    message = getattr(exc, "message", None)
    assert message == expected or str(exc) == expected, (message, str(exc))
    assert rec.connect_calls == []


def test_duckdb_statement_timeout_unsupported(repo_root):
    pytest.importorskip("duckdb")
    root, events_path = repo_root
    target = make_target("duckdb", {"path": ":memory:", "statement_timeout": 3}, database=None)
    conn = connectors.connect(target, repo_root=str(root))
    try:
        rows = conn.query("SELECT 1 AS one")
        assert [dict(r) if not isinstance(r, dict) else r for r in rows] == [{"one": 1}]
    finally:
        safe_close(conn)
    assert_unsupported_warning(events_path, "statement_timeout is not supported on duckdb; ignored")