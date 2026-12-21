# hotdocs-criterion: sha256:62d747146bd54717119654105f603e77d7dd8d399f4b0d428898190423653489
import dataclasses
import importlib.machinery
import json
import sys
import types
from pathlib import Path

import pytest

import connectors


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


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


LOGGING_SOURCE_TAIL = (
    "import json\n"
    "\n"
    "_state = {'secrets': []}\n"
    "\n"
    "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
    "    return None\n"
    "\n"
    "def log(level, event, msg, **fields):\n"
    "    rec = {'level': level, 'event': event, 'msg': msg}\n"
    "    rec.update({k: (v if isinstance(v, (str, int, float, bool, type(None))) else repr(v)) for k, v in fields.items()})\n"
    "    with open(_EVENT_LOG, 'a', encoding='utf-8') as fh:\n"
    "        fh.write(json.dumps(rec) + '\\n')\n"
    "    return None\n"
    "\n"
    "def register_secret(value):\n"
    "    if value:\n"
    "        _state['secrets'].append(str(value))\n"
    "    return None\n"
    "\n"
    "def redact(text):\n"
    "    out = text\n"
    "    for s in _state['secrets']:\n"
    "        out = out.replace(s, '****')\n"
    "    return out\n"
    "\n"
    "def invocation_id():\n"
    "    return '00000000-0000-0000-0000-000000000000'\n"
    "\n"
    "def reset():\n"
    "    _state['secrets'] = []\n"
    "    return None\n"
)


def make_repo_root(tmp_path):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "events.log"
    log_path.write_text("", encoding="utf-8")
    dep_dir = repo_root / "gen" / "dmt-logging"
    dep_dir.mkdir(parents=True)
    source = "_EVENT_LOG = " + repr(str(log_path)) + "\n" + LOGGING_SOURCE_TAIL
    (dep_dir / "dmt_logging.py").write_text(source, encoding="utf-8")
    return str(repo_root), log_path


def read_events(log_path):
    lines = Path(log_path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def assert_unsupported_warning(log_path, message):
    events = read_events(log_path)
    matching = [
        e
        for e in events
        if e.get("event") == "connect.timeout_unsupported"
        and e.get("level") in ("warn", "warning")
        and e.get("msg") == message
    ]
    assert matching, "no warning event with message " + repr(message) + "; got " + repr(events)


class RecordingCursor:
    def __init__(self, raw):
        self._raw = raw
        self.description = None
        self.rowcount = -1

    def execute(self, sql, *args, **kwargs):
        self._raw.statements.append(sql)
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
        self.close()
        return False

    def __iter__(self):
        return iter([])


class RecordingRaw:
    def __init__(self):
        self.statements = []
        self.description = None
        self.rowcount = -1

    def execute(self, sql, *args, **kwargs):
        self.statements.append(sql)
        return RecordingCursor(self)

    def cursor(self, *args, **kwargs):
        return RecordingCursor(self)

    def fetchall(self):
        return []

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class SnowflakeRaw(RecordingRaw):
    def autocommit(self, value):
        self.autocommit_calls = getattr(self, "autocommit_calls", []) + [value]
        return None


class FakeDriver:
    def __init__(self, raw_cls=RecordingRaw):
        self.calls = []
        self.raws = []
        self._raw_cls = raw_cls

    def connect(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        raw = self._raw_cls()
        self.raws.append(raw)
        return raw


def install_module(monkeypatch, name, driver=None):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None)
    if driver is not None:
        mod.connect = driver.connect
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_postgres_applies_lock_then_statement_timeout(tmp_path, monkeypatch):
    repo_root, _ = make_repo_root(tmp_path)
    driver = FakeDriver()
    install_module(monkeypatch, "psycopg", driver)
    target = make_target("postgres", {"host": "h", "lock_timeout": 5, "statement_timeout": 1.5})
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        assert len(driver.raws) == 1
        assert driver.raws[0].statements == ["SET lock_timeout = 5000", "SET statement_timeout = 1500"]
    finally:
        close_quietly(conn)


def test_snowflake_session_parameters(tmp_path, monkeypatch):
    repo_root, _ = make_repo_root(tmp_path)
    driver = FakeDriver(SnowflakeRaw)
    pkg = install_module(monkeypatch, "snowflake")
    connector = install_module(monkeypatch, "snowflake.connector", driver)
    pkg.__path__ = []
    pkg.connector = connector
    target = make_target(
        "snowflake",
        {"account": "a", "user": "u", "password": "p", "lock_timeout": 2.5, "statement_timeout": 60},
    )
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        assert len(driver.calls) == 1
        _, kwargs = driver.calls[0]
        params = kwargs["session_parameters"]
        assert params == {"QUERY_TAG": "dmt", "LOCK_TIMEOUT": 3, "STATEMENT_TIMEOUT_IN_SECONDS": 60}
        assert list(params.keys())[0] == "QUERY_TAG"
    finally:
        close_quietly(conn)


def test_sqlserver_lock_statement_and_raw_timeout(tmp_path, monkeypatch):
    repo_root, _ = make_repo_root(tmp_path)
    driver = FakeDriver()
    install_module(monkeypatch, "pyodbc", driver)
    target = make_target(
        "sqlserver",
        {"server": "s", "user": "u", "password": "p", "lock_timeout": 1, "statement_timeout": 30.2},
    )
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        assert len(driver.raws) == 1
        raw = driver.raws[0]
        assert raw.statements == ["SET LOCK_TIMEOUT 1000"]
        assert raw.timeout == 31
    finally:
        close_quietly(conn)


def test_oracle_ddl_lock_timeout_and_call_timeout(tmp_path, monkeypatch):
    repo_root, _ = make_repo_root(tmp_path)
    driver = FakeDriver()
    install_module(monkeypatch, "oracledb", driver)
    target = make_target(
        "oracle",
        {"user": "u", "password": "p", "dsn": "d", "lock_timeout": 10, "statement_timeout": 4},
    )
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        assert len(driver.raws) == 1
        raw = driver.raws[0]
        assert raw.statements == ["ALTER SESSION SET DDL_LOCK_TIMEOUT = 10"]
        assert raw.call_timeout == 4000
    finally:
        close_quietly(conn)


def test_redshift_statement_timeout_and_lock_unsupported(tmp_path, monkeypatch):
    repo_root, log_path = make_repo_root(tmp_path)
    driver = FakeDriver()
    install_module(monkeypatch, "redshift_connector", driver)
    target = make_target(
        "redshift",
        {"host": "h", "user": "u", "password": "p", "lock_timeout": 5, "statement_timeout": 7},
    )
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        assert len(driver.raws) == 1
        assert driver.raws[0].statements == ["SET statement_timeout TO 7000"]
        assert_unsupported_warning(log_path, "lock_timeout is not supported on redshift; ignored")
    finally:
        close_quietly(conn)


@pytest.mark.parametrize(
    "credentials, message",
    [
        ({"host": "h", "lock_timeout": 0}, "lock_timeout must be a positive number of seconds"),
        ({"host": "h", "statement_timeout": "5"}, "statement_timeout must be a positive number of seconds"),
        ({"host": "h", "lock_timeout": True}, "lock_timeout must be a positive number of seconds"),
    ],
)
def test_invalid_timeouts_raise_before_driver(tmp_path, monkeypatch, credentials, message):
    repo_root, _ = make_repo_root(tmp_path)
    driver = FakeDriver()
    install_module(monkeypatch, "psycopg", driver)
    target = make_target("postgres", credentials)
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target, repo_root=repo_root)
    exc = excinfo.value
    text = str(exc)
    attr = getattr(exc, "message", None)
    assert text == message or attr == message or text.endswith(message), (
        "unexpected message " + repr(text)
    )
    assert driver.calls == []


def test_duckdb_statement_timeout_unsupported(tmp_path):
    pytest.importorskip("duckdb")
    repo_root, log_path = make_repo_root(tmp_path)
    target = make_target("duckdb", {"path": ":memory:", "statement_timeout": 3}, database=None)
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        rows = conn.query("SELECT 1 AS one")
        assert len(rows) == 1
        assert field(rows[0], "one") == 1
        assert rows == [{"one": 1}]
        assert_unsupported_warning(log_path, "statement_timeout is not supported on duckdb; ignored")
    finally:
        close_quietly(conn)