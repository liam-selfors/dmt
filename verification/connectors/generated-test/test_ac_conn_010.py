# hotdocs-criterion: sha256:169384229f5be9a2d1b37fc0d4cd5b6ca5dc5c9fd266a15498585d92353e4bc9
import dataclasses
import importlib.util
import io
import json
import sys
import time
import types
from pathlib import Path

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def make_target(adapter, credentials, database=None):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


class FakeCursor:
    description = None

    def execute(self, sql, params=None):
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakePgConn:
    def __init__(self):
        object.__setattr__(self, "autocommit_log", [])
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "_autocommit", None)

    def __setattr__(self, name, value):
        if name == "autocommit":
            self.autocommit_log.append(value)
            object.__setattr__(self, "_autocommit", value)
            return
        object.__setattr__(self, name, value)

    def __getattr__(self, name):
        if name == "autocommit":
            return object.__getattribute__(self, "_autocommit")
        raise AttributeError(name)

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def execute(self, sql, params=None):
        return FakeCursor()

    def close(self):
        self.calls.append("close")


class FakeSfConn:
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

    def execute(self, sql, params=None):
        return FakeCursor()

    def close(self):
        self.calls.append("close")


def test_postgres_transactions(monkeypatch):
    connect_calls = []
    raws = []

    def fake_connect(*args, **kwargs):
        connect_calls.append((args, kwargs))
        raw = FakePgConn()
        raws.append(raw)
        return raw

    psycopg = types.ModuleType("psycopg")
    psycopg.connect = fake_connect
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)

    conn = connectors.connect(make_target("postgres", {"dsn": "postgresql://x"}))
    conn.begin()
    conn.commit()
    conn.begin()
    conn.rollback()

    assert len(connect_calls) == 1
    args, kwargs = connect_calls[0]
    assert args == ("postgresql://x",)
    assert kwargs == {"application_name": "dmt", "connect_timeout": None, "autocommit": True}

    raw = raws[0]
    assert raw.autocommit_log == [True, False, True, False, True]
    tx_calls = [c for c in raw.calls if c in ("commit", "rollback")]
    assert tx_calls == ["commit", "rollback"]


def test_snowflake_transactions(monkeypatch):
    raws = []

    def fake_connect(*args, **kwargs):
        raw = FakeSfConn()
        raws.append(raw)
        return raw

    snowflake = types.ModuleType("snowflake")
    snowflake.__path__ = []
    connector = types.ModuleType("snowflake.connector")
    connector.connect = fake_connect
    snowflake.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)

    conn = connectors.connect(
        make_target("snowflake", {"account": "a", "user": "u", "password": "p"})
    )
    assert len(raws) == 1
    raw = raws[0]
    before = len(raw.autocommit_calls)
    conn.begin()
    conn.commit()

    assert raw.autocommit_calls[before:] == [False, True]
    assert [c for c in raw.calls if c in ("commit", "rollback")] == ["commit"]


def _dmt_logging():
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "dmt-logging"
    path = base / "dmt_logging.py"
    if not path.is_file():
        path = base / "dmt_logging" / "__init__.py"
    existing = sys.modules.get("dmt_logging")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_logging")


def test_duckdb_sql_run_duration(monkeypatch):
    dmt_logging = _dmt_logging()
    dmt_logging.reset()
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)
    try:
        conn = connectors.connect(make_target("duckdb", {}))
        try:
            values = [10.0, 10.25]
            state = {"i": 0}

            def fake_monotonic():
                i = state["i"]
                state["i"] = i + 1
                return values[i] if i < len(values) else values[-1]

            monkeypatch.setattr(time, "monotonic", fake_monotonic)
            conn.query("SELECT 1")
            monkeypatch.undo()
        finally:
            conn.close()

        records = []
        for line in buf.getvalue().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        runs = [r for r in records if field(r, "event") == "sql.run"]
        assert runs, buf.getvalue()
        assert field(runs[-1], "duration_ms") == 250
    finally:
        dmt_logging.reset()