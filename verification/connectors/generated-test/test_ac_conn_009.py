# hotdocs-criterion: sha256:dff43f77789f0c993995d6a07008639db704690af33ec4a02e4579a024ec2b8c
"""AC-CONN-009: connect calls pyodbc and duckdb exactly as DriverCalls.md states."""

import dataclasses
import importlib.util
import sys
import types
from pathlib import Path

import pytest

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
class _LocalTargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _target_config_class():
    try:
        gen = next(
            p for p in Path(connectors.__file__).resolve().parents if p.name == "gen"
        )
    except StopIteration:
        return _LocalTargetConfig
    base = gen / "project-config"
    flat = base / "project_config.py"
    pkg = base / "project_config" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return _LocalTargetConfig
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.TargetConfig
        except OSError:
            pass
    module = load_module(str(path), "project_config")
    return module.TargetConfig


def make_target(adapter_type, credentials):
    creds = dict(credentials)
    creds["database"] = "db1"
    creds["connect_timeout"] = 9
    cls = _target_config_class()
    return cls(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database="db1",
        threads=4,
        credentials=creds,
    )


# ---------------------------------------------------------------- fake drivers


class FakeCursor:
    def __init__(self, owner):
        self.owner = owner
        self.description = None

    def execute(self, sql, *args):
        self.owner.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeOdbcConnection:
    def __init__(self):
        self.autocommit = False
        self.timeout = 0
        self.executed = []
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def execute(self, sql, *args):
        self.executed.append(sql)
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class FakeDuckConnection:
    def __init__(self):
        self.executed = []
        self.description = None
        self.closed = False

    def execute(self, sql, *args):
        self.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def cursor(self):
        return FakeCursor(self)

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def fake_pyodbc(monkeypatch):
    calls = []
    conns = []
    mod = types.ModuleType("pyodbc")

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        conn = FakeOdbcConnection()
        conns.append(conn)
        return conn

    class Error(Exception):
        pass

    mod.connect = connect
    mod.Error = Error
    mod.DatabaseError = Error
    mod.OperationalError = Error
    mod.InterfaceError = Error
    mod.calls = calls
    mod.conns = conns
    monkeypatch.setitem(sys.modules, "pyodbc", mod)
    return mod


@pytest.fixture
def fake_duckdb(monkeypatch):
    calls = []
    conns = []
    mod = types.ModuleType("duckdb")

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        conn = FakeDuckConnection()
        conns.append(conn)
        return conn

    class Error(Exception):
        pass

    mod.connect = connect
    mod.Error = Error
    mod.calls = calls
    mod.conns = conns
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return mod


def _close(conn):
    try:
        conn.close()
    except Exception:
        pass


# ---------------------------------------------------------------- tests


def test_sqlserver_user_password(fake_pyodbc):
    target = make_target("sqlserver", {"server": "s", "user": "u", "password": "p"})
    conn = connectors.connect(target)
    try:
        assert len(fake_pyodbc.calls) == 1
        args, kwargs = fake_pyodbc.calls[0]
        assert args == (
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER=s,1433;DATABASE=db1;"
            "Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",
        )
        assert kwargs == {"timeout": 9}
    finally:
        _close(conn)


def test_fabric_service_principal(fake_pyodbc):
    target = make_target(
        "fabric",
        {
            "server": "f",
            "port": 1444,
            "encrypt": False,
            "trust_cert": True,
            "authentication": "ActiveDirectoryServicePrincipal",
            "client_id": "c",
            "client_secret": "k",
            "tenant_id": "t",
        },
    )
    conn = connectors.connect(target)
    try:
        assert len(fake_pyodbc.calls) == 1
        args, kwargs = fake_pyodbc.calls[0]
        assert len(args) == 1
        assert args[0] == (
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;"
            "Encrypt=no;TrustServerCertificate=yes;"
            "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k"
        )
    finally:
        _close(conn)


def test_synapse_active_directory_default(fake_pyodbc):
    target = make_target(
        "synapse", {"server": "y", "authentication": "ActiveDirectoryDefault"}
    )
    conn = connectors.connect(target)
    try:
        assert len(fake_pyodbc.calls) == 1
        args, kwargs = fake_pyodbc.calls[0]
        assert len(args) == 1
        conn_str = args[0]
        assert conn_str.endswith(";Authentication=ActiveDirectoryDefault")
        assert "UID=" not in conn_str
    finally:
        _close(conn)


def test_duckdb_memory_with_extensions(fake_duckdb):
    target = make_target("duckdb", {"path": ":memory:", "extensions": ["json", "icu"]})
    conn = connectors.connect(target)
    try:
        assert len(fake_duckdb.calls) == 1
        args, kwargs = fake_duckdb.calls[0]
        assert args == ()
        assert kwargs == {"database": ":memory:", "read_only": False}
        raw = fake_duckdb.conns[0]
        ext_statements = [
            s for s in raw.executed
            if isinstance(s, str) and s.split(" ", 1)[0] in ("INSTALL", "LOAD")
        ]
        assert ext_statements == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]
    finally:
        _close(conn)