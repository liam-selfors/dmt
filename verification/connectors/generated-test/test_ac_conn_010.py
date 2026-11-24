# hotdocs-criterion: sha256:7c2a05a6ff4a8fbee3c6f4e95b01e289d5468d154d673ee166f97025b1114878
import importlib.machinery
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
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict = dc_field(default_factory=dict)


def make_target(adapter_type, credentials, database=None):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def fake_module(name, **attrs):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None)
    for k, v in attrs.items():
        setattr(mod, k, v)
    return mod


class FakeCursor:
    def __init__(self):
        self.description = None
        self.rowcount = 0

    def execute(self, *args, **kwargs):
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
        return False


class FakePgRaw:
    def __init__(self):
        object.__setattr__(self, "autocommit_values", [])
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "_autocommit", None)

    @property
    def autocommit(self):
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value):
        self.autocommit_values.append(value)
        object.__setattr__(self, "_autocommit", value)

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


class FakeSfRaw:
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

    def close(self):
        self.calls.append("close")


class FakeDuckRaw:
    def __init__(self):
        self.executed = []
        self.description = None
        self._rows = []

    def execute(self, sql, *args, **kwargs):
        self.executed.append(sql)
        self.description = [("one", None, None, None, None, None, None)]
        self._rows = [(1,)]
        return self

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def cursor(self):
        raise AssertionError("duckdb statements must not use raw.cursor()")

    def close(self):
        pass


def test_postgres_transactions(monkeypatch):
    received = []
    raws = []

    def pg_connect(*args, **kwargs):
        received.append((args, kwargs))
        raw = FakePgRaw()
        raws.append(raw)
        return raw

    monkeypatch.setitem(sys.modules, "psycopg", fake_module("psycopg", connect=pg_connect))

    conn = connectors.connect(make_target("postgres", {"dsn": "postgresql://x"}))
    try:
        conn.begin()
        conn.commit()
        conn.begin()
        conn.rollback()
    finally:
        pass

    assert received == [
        (("postgresql://x",), {"application_name": "dmt", "connect_timeout": None, "autocommit": True})
    ]
    raw = raws[0]
    assert raw.autocommit_values == [True, False, True, False, True]
    assert raw.calls.count("commit") == 1
    assert raw.calls.count("rollback") == 1
    assert raw.calls.index("commit") < raw.calls.index("rollback")
    conn.close()


def test_snowflake_transactions(monkeypatch):
    raws = []

    def sf_connect(*args, **kwargs):
        raw = FakeSfRaw()
        raws.append(raw)
        return raw

    connector_mod = fake_module("snowflake.connector", connect=sf_connect)
    pkg = fake_module("snowflake", connector=connector_mod)
    pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "snowflake", pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector_mod)

    conn = connectors.connect(make_target("snowflake", {"account": "a", "user": "u", "password": "p"}))
    raw = raws[0]
    before = len(raw.autocommit_calls)
    conn.begin()
    conn.commit()
    assert raw.autocommit_calls[before:] == [False, True]
    assert raw.calls.count("commit") == 1
    conn.close()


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
    def duck_connect(*args, **kwargs):
        return FakeDuckRaw()

    monkeypatch.setitem(sys.modules, "duckdb", fake_module("duckdb", connect=duck_connect))

    dmt_logging = _load_dmt_logging()
    conn = connectors.connect(make_target("duckdb", {"path": ":memory:"}))

    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)
    try:
        values = [10.0, 10.25]

        def fake_monotonic():
            if values:
                return values.pop(0)
            return 10.25

        monkeypatch.setattr(time, "monotonic", fake_monotonic)
        if hasattr(connectors, "monotonic"):
            monkeypatch.setattr(connectors, "monotonic", fake_monotonic)

        conn.query("SELECT 1")
        monkeypatch.undo()
        monkeypatch.setitem(sys.modules, "duckdb", fake_module("duckdb", connect=duck_connect))

        records = []
        for line in buf.getvalue().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        runs = [r for r in records if r.get("event") == "sql.run"]
        assert runs, buf.getvalue()
        assert runs[-1]["duration_ms"] == 250
    finally:
        dmt_logging.reset()
        conn.close()