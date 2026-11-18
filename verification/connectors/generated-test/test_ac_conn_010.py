# hotdocs-criterion: sha256:bf73bce767415a607b8e34897381b50890ba24e9c5f1c1c30496ec44a79926ad
import dataclasses
import importlib.machinery
import json
import sys
import time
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_target(adapter_type, credentials, database=None):
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def write_fake_logging(repo_root, log_path):
    d = Path(repo_root) / "gen" / "dmt-logging"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "\n"
        "_LOG_PATH = " + repr(str(log_path)) + "\n"
        "_STATE = {'fmt': None, 'level': 'info', 'stream': None, 'log_path': None,\n"
        "          'secrets': [], 'invocation_id': uuid.uuid4().hex}\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _STATE['fmt'] = fmt\n"
        "    _STATE['level'] = level\n"
        "    _STATE['stream'] = stream\n"
        "    _STATE['log_path'] = log_path\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    record = {'ts': '2026-11-16T10:00:00.000Z', 'level': level, 'event': event,\n"
        "              'msg': msg, 'invocation_id': _STATE['invocation_id']}\n"
        "    for k, v in fields.items():\n"
        "        record[k] = v\n"
        "    with open(_LOG_PATH, 'a') as fh:\n"
        "        fh.write(json.dumps(record, default=str) + '\\n')\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _STATE['secrets'].append(value)\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    for s in _STATE['secrets']:\n"
        "        text = text.replace(s, '***')\n"
        "    return text\n"
        "\n"
        "def invocation_id():\n"
        "    return _STATE['invocation_id']\n"
        "\n"
        "def reset():\n"
        "    _STATE['fmt'] = None\n"
        "    _STATE['level'] = 'info'\n"
        "    _STATE['stream'] = None\n"
        "    _STATE['log_path'] = None\n"
        "    _STATE['secrets'] = []\n"
        "    _STATE['invocation_id'] = uuid.uuid4().hex\n"
        "    return None\n"
    )
    (d / "dmt_logging.py").write_text(src)


def read_log(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def new_module(name):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None)
    return mod


class FakeCursor:
    def __init__(self):
        self.description = [("x",)]
        self.rowcount = 0

    def execute(self, *args, **kwargs):
        return self

    def fetchall(self):
        return [(1,)]

    def fetchone(self):
        return (1,)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class PgRaw:
    def __init__(self):
        object.__setattr__(self, "autocommit_log", [])
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "autocommit", True)

    def __setattr__(self, name, value):
        if name == "autocommit":
            self.autocommit_log.append(value)
        object.__setattr__(self, name, value)

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def execute(self, *args, **kwargs):
        return FakeCursor()

    def close(self):
        self.calls.append("close")


class SfRaw:
    def __init__(self):
        self.autocommit_calls = []
        self.calls = []

    def autocommit(self, flag):
        self.autocommit_calls.append(flag)

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def execute(self, *args, **kwargs):
        return FakeCursor()

    def close(self):
        self.calls.append("close")


def _error_classes(mod):
    class Error(Exception):
        pass

    class DatabaseError(Error):
        pass

    class OperationalError(DatabaseError):
        pass

    class InterfaceError(Error):
        pass

    class ProgrammingError(DatabaseError):
        pass

    mod.Error = Error
    mod.DatabaseError = DatabaseError
    mod.OperationalError = OperationalError
    mod.InterfaceError = InterfaceError
    mod.ProgrammingError = ProgrammingError


def _close(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_postgres_transactions(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "log.jsonl"
    write_fake_logging(repo_root, log_path)

    recorded = {"calls": [], "raws": []}
    psycopg = new_module("psycopg")
    _error_classes(psycopg)

    def connect(*args, **kwargs):
        recorded["calls"].append((args, kwargs))
        raw = PgRaw()
        recorded["raws"].append(raw)
        return raw

    psycopg.connect = connect
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)

    target = make_target("postgres", {"dsn": "postgresql://x"})
    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        conn.begin()
        conn.commit()
        conn.begin()
        conn.rollback()

        assert len(recorded["calls"]) == 1
        args, kwargs = recorded["calls"][0]
        assert args == ("postgresql://x",)
        assert kwargs == {"application_name": "dmt", "connect_timeout": None, "autocommit": True}

        raw = recorded["raws"][0]
        assert raw.autocommit_log == [True, False, True, False, True]
        tx_calls = [c for c in raw.calls if c in ("commit", "rollback")]
        assert tx_calls == ["commit", "rollback"]
    finally:
        _close(conn)


def test_snowflake_transactions(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "log.jsonl"
    write_fake_logging(repo_root, log_path)

    recorded = {"calls": [], "raws": []}
    snowflake = new_module("snowflake")
    connector = new_module("snowflake.connector")
    errors = new_module("snowflake.connector.errors")
    _error_classes(errors)
    _error_classes(connector)
    connector.errors = errors

    def connect(*args, **kwargs):
        recorded["calls"].append((args, kwargs))
        raw = SfRaw()
        recorded["raws"].append(raw)
        return raw

    connector.connect = connect
    connector.DictCursor = FakeCursor
    snowflake.connector = connector
    snowflake.__path__ = []
    connector.__path__ = []
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)
    monkeypatch.setitem(sys.modules, "snowflake.connector.errors", errors)

    target = make_target("snowflake", {"account": "a", "user": "u", "password": "p"})
    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        assert len(recorded["raws"]) == 1
        raw = recorded["raws"][0]
        before = len(raw.autocommit_calls)
        conn.begin()
        conn.commit()
        assert raw.autocommit_calls[before:] == [False, True]
        assert [c for c in raw.calls if c in ("commit", "rollback")] == ["commit"]
    finally:
        _close(conn)


class FakeDuckRaw:
    def __init__(self):
        self.description = None

    def execute(self, sql, *args, **kwargs):
        self.description = [("x",)]
        return self

    def fetchall(self):
        return [(1,)]

    def fetchone(self):
        return (1,)

    def cursor(self):
        return self

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_duckdb_query_duration_ms(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "log.jsonl"
    write_fake_logging(repo_root, log_path)

    try:
        import duckdb  # noqa: F401
    except ImportError:
        duck = new_module("duckdb")
        _error_classes(duck)
        duck.connect = lambda *a, **k: FakeDuckRaw()
        monkeypatch.setitem(sys.modules, "duckdb", duck)

    target = make_target("duckdb", {"path": ":memory:"})
    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        Path(log_path).write_text("")

        values = [10.0, 10.25]
        state = {"i": 0}

        def fake_monotonic():
            i = state["i"]
            state["i"] = i + 1
            return values[i] if i < len(values) else values[-1]

        orig_time_monotonic = time.monotonic
        had_attr = hasattr(connectors, "monotonic")
        orig_attr = getattr(connectors, "monotonic", None)
        time.monotonic = fake_monotonic
        if had_attr:
            connectors.monotonic = fake_monotonic
        try:
            conn.query("SELECT 1")
        finally:
            time.monotonic = orig_time_monotonic
            if had_attr:
                connectors.monotonic = orig_attr

        records = [r for r in read_log(log_path) if r.get("event") == "sql.run"]
        assert records, "no sql.run event was logged"
        assert field(records[-1], "duration_ms") == 250
    finally:
        _close(conn)