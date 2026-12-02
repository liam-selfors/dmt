# hotdocs-criterion: sha256:4d05d92e7cbead35f7db59cc76666276d0636b4d345c0eeeb106ce29e7de3410
import importlib.util
import io
import json
import sys
import time
import types
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import pytest

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)


def _error_classes(module):
    class Error(Exception):
        pass

    class DatabaseError(Error):
        pass

    class OperationalError(DatabaseError):
        pass

    class ProgrammingError(DatabaseError):
        pass

    module.Error = Error
    module.DatabaseError = DatabaseError
    module.OperationalError = OperationalError
    module.ProgrammingError = ProgrammingError
    errors = types.ModuleType(module.__name__ + ".errors")
    errors.Error = Error
    errors.DatabaseError = DatabaseError
    errors.OperationalError = OperationalError
    errors.ProgrammingError = ProgrammingError
    module.errors = errors
    return errors


class FakeCursor:
    def __init__(self):
        self.description = None

    def execute(self, sql, params=None):
        self.description = None
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakePgRaw:
    def __init__(self):
        object.__setattr__(self, "events", [])
        object.__setattr__(self, "_autocommit", True)

    @property
    def autocommit(self):
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value):
        self.events.append(("autocommit", value))
        object.__setattr__(self, "_autocommit", value)

    def commit(self):
        self.events.append(("commit",))

    def rollback(self):
        self.events.append(("rollback",))

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def execute(self, sql, params=None):
        return FakeCursor()

    def close(self):
        self.events.append(("close",))


class FakeSfRaw:
    def __init__(self):
        self.events = []

    def autocommit(self, flag):
        self.events.append(("autocommit", flag))

    def commit(self):
        self.events.append(("commit",))

    def rollback(self):
        self.events.append(("rollback",))

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def close(self):
        self.events.append(("close",))


def test_postgres_transactions(monkeypatch):
    calls = []
    raws = []

    psycopg = types.ModuleType("psycopg")
    _error_classes(psycopg)

    def connect(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        raw = FakePgRaw()
        raws.append(raw)
        return raw

    psycopg.connect = connect
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)
    monkeypatch.setitem(sys.modules, "psycopg.errors", psycopg.errors)

    target = TargetConfig(
        type="postgres", schema="public", database=None,
        credentials={"dsn": "postgresql://x"},
    )
    conn = connectors.connect(target)
    try:
        conn.begin()
        conn.commit()
        conn.begin()
        conn.rollback()
    finally:
        pass

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ("postgresql://x",)
    assert kwargs == {"application_name": "dmt", "connect_timeout": None, "autocommit": True}

    raw = raws[0]
    events = [e for e in raw.events if e[0] != "close"]
    ac_values = [e[1] for e in events if e[0] == "autocommit"]
    assert ac_values == [True, False, True, False, True]
    method_calls = [e[0] for e in events if e[0] in ("commit", "rollback")]
    assert method_calls == ["commit", "rollback"]

    try:
        conn.close()
    except Exception:
        pass


def test_snowflake_transactions(monkeypatch):
    raws = []

    snowflake = types.ModuleType("snowflake")
    sf_connector = types.ModuleType("snowflake.connector")
    _error_classes(sf_connector)

    def connect(*args, **kwargs):
        raw = FakeSfRaw()
        raws.append(raw)
        return raw

    sf_connector.connect = connect
    snowflake.connector = sf_connector
    snowflake.__path__ = []
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", sf_connector)
    monkeypatch.setitem(sys.modules, "snowflake.connector.errors", sf_connector.errors)

    target = TargetConfig(
        type="snowflake", schema="public", database=None,
        credentials={"account": "a", "user": "u", "password": "p"},
    )
    conn = connectors.connect(target)
    assert len(raws) == 1
    raw = raws[0]
    before = len(raw.events)
    conn.begin()
    conn.commit()
    after_events = raw.events[before:]
    ac_calls = [e[1] for e in after_events if e[0] == "autocommit"]
    assert ac_calls == [False, True]
    assert ("commit",) in after_events

    try:
        conn.close()
    except Exception:
        pass


def _load_dmt_logging():
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "dmt-logging"
    path = base / "dmt_logging.py" if (base / "dmt_logging.py").is_file() else base / "dmt_logging" / "__init__.py"
    existing = sys.modules.get("dmt_logging")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_logging")


def test_duckdb_sql_run_duration(monkeypatch):
    pytest.importorskip("duckdb")
    dmt_logging = _load_dmt_logging()
    buf = io.StringIO()
    dmt_logging.reset()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)
    try:
        target = TargetConfig(type="duckdb", schema="main", credentials={})
        conn = connectors.connect(target)
        try:
            values = [10.0, 10.25]

            def fake_monotonic():
                if len(values) > 1:
                    return values.pop(0)
                return values[0]

            start = len(buf.getvalue())
            monkeypatch.setattr(time, "monotonic", fake_monotonic)
            if hasattr(connectors, "monotonic"):
                monkeypatch.setattr(connectors, "monotonic", fake_monotonic)
            conn.query("SELECT 1")
            monkeypatch.undo()
            text = buf.getvalue()[start:]
        finally:
            conn.close()
    finally:
        dmt_logging.reset()

    records = [json.loads(line) for line in text.splitlines() if line.strip()]
    runs = [r for r in records if r.get("event") == "sql.run"]
    assert runs, text
    assert runs[-1]["duration_ms"] == 250