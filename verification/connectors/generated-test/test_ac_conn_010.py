# hotdocs-criterion: sha256:50abd60bdce256f6fb9c1e1e405e658d7461b3d10204e539935659052e8ea5cd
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


@dataclass
class TargetConfig:
    profile_name: str = "p"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _make_module(name, is_package=False):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=is_package)
    if is_package:
        mod.__path__ = []
    return mod


class _FakeCursor:
    def __init__(self):
        self.description = [("one",)]

    def execute(self, sql, params=None):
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
        self.close()
        return False


# ---------------------------------------------------------------- postgres


class _PgRaw:
    def __init__(self):
        object.__setattr__(self, "autocommit_log", [])
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "_autocommit", True)

    @property
    def autocommit(self):
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value):
        self.autocommit_log.append(value)
        object.__setattr__(self, "_autocommit", value)

    def cursor(self, *a, **k):
        return _FakeCursor()

    def execute(self, sql, params=None):
        return _FakeCursor()

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")


def test_postgres_driver_call_and_transactions(monkeypatch):
    record = {}

    psycopg = _make_module("psycopg")

    def fake_connect(*args, **kwargs):
        raw = _PgRaw()
        record["args"] = args
        record["kwargs"] = kwargs
        record["raw"] = raw
        return raw

    psycopg.connect = fake_connect
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)

    target = TargetConfig(type="postgres", schema="public",
                          credentials={"dsn": "postgresql://x"})
    conn = connectors.connect(target)
    conn.begin()
    conn.commit()
    conn.begin()
    conn.rollback()

    assert record["args"] == ("postgresql://x",)
    assert record["kwargs"] == {"application_name": "dmt",
                                "connect_timeout": None,
                                "autocommit": True}
    raw = record["raw"]
    assert raw.autocommit_log == [True, False, True, False, True]
    tx_calls = [c for c in raw.calls if c in ("commit", "rollback")]
    assert tx_calls == ["commit", "rollback"]
    conn.close()


# ---------------------------------------------------------------- snowflake


class _SfRaw:
    def __init__(self):
        self.autocommit_calls = []
        self.calls = []

    def autocommit(self, flag):
        self.autocommit_calls.append(flag)

    def cursor(self, *a, **k):
        return _FakeCursor()

    def execute_string(self, *a, **k):
        return []

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")


def test_snowflake_transactions(monkeypatch):
    record = {}

    snowflake = _make_module("snowflake", is_package=True)
    connector = _make_module("snowflake.connector")

    def fake_connect(*args, **kwargs):
        raw = _SfRaw()
        record["raw"] = raw
        record["kwargs"] = kwargs
        return raw

    connector.connect = fake_connect
    snowflake.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)

    target = TargetConfig(type="snowflake", schema="s",
                          credentials={"account": "a", "user": "u", "password": "p"})
    conn = connectors.connect(target)
    raw = record["raw"]
    before = len(raw.autocommit_calls)
    conn.begin()
    conn.commit()

    assert raw.autocommit_calls[before:] == [False, True]
    assert raw.calls.count("commit") == 1
    conn.close()


# ---------------------------------------------------------------- duckdb timing


class _DuckRaw:
    def __init__(self):
        self.description = None
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql))
        self.description = [("one", None, None, None, None, None, None)]
        return self

    def fetchall(self):
        return [(1,)]

    def fetchone(self):
        return (1,)

    def cursor(self):
        raise AssertionError("duckdb statements must not run on raw.cursor()")

    def begin(self):
        self.calls.append("begin")

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")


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
    duckdb = _make_module("duckdb")

    def fake_connect(*args, **kwargs):
        return _DuckRaw()

    duckdb.connect = fake_connect
    monkeypatch.setitem(sys.modules, "duckdb", duckdb)

    dmt_logging = _load_dmt_logging()
    dmt_logging.reset()
    buf = io.StringIO()
    try:
        dmt_logging.configure(fmt="json", level="debug", stream=buf)

        target = TargetConfig(type="duckdb", schema="main", credentials={})
        conn = connectors.connect(target)

        values = [10.0, 10.25]

        def fake_monotonic():
            if len(values) > 1:
                return values.pop(0)
            return values[0]

        start = len(buf.getvalue())
        monkeypatch.setattr(time, "monotonic", fake_monotonic)
        if hasattr(connectors, "monotonic"):
            monkeypatch.setattr(connectors, "monotonic", fake_monotonic)
        try:
            conn.query("SELECT 1")
        finally:
            monkeypatch.undo()
            sys.modules["duckdb"] = duckdb  # keep fake for close

        output = buf.getvalue()[start:]
        events = []
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        runs = [e for e in events if e.get("event") == "sql.run"]
        assert runs, "no sql.run event logged: " + repr(output)
        assert runs[-1]["duration_ms"] == 250
        conn.close()
    finally:
        sys.modules.pop("duckdb", None) if sys.modules.get("duckdb") is duckdb else None
        dmt_logging.reset()