# hotdocs-criterion: sha256:7bf2815ee6554272ca51c97d46f64c2147d7e7f0e2a8b84fdff95244148f2c41
import dataclasses
import importlib.machinery
import sys
import types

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


def make_target(adapter_type, credentials, database="db1"):
    creds = dict(credentials)
    if database is not None:
        creds["database"] = database
    creds["connect_timeout"] = 9
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=creds,
    )


class FakeCursor:
    def __init__(self, log):
        self.log = log
        self.description = None

    def execute(self, sql, *params):
        self.log.append(("cursor.execute", sql))
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakePyodbcRaw:
    def __init__(self, log):
        self.log = log
        self.autocommit = False
        self.description = None

    def cursor(self):
        return FakeCursor(self.log)

    def execute(self, sql, *params):
        self.log.append(("execute", sql))
        return FakeCursor(self.log)

    def commit(self):
        self.log.append(("commit",))

    def rollback(self):
        self.log.append(("rollback",))

    def close(self):
        self.log.append(("close",))


class FakeDuckdbRaw:
    def __init__(self, log):
        self.log = log
        self.description = None

    def execute(self, sql, *params):
        self.log.append(sql)
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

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


def install_fake_pyodbc(monkeypatch):
    calls = []
    raw_log = []
    mod = types.ModuleType("pyodbc")
    mod.__spec__ = importlib.machinery.ModuleSpec("pyodbc", None)

    class Error(Exception):
        pass

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakePyodbcRaw(raw_log)

    mod.Error = Error
    mod.DatabaseError = Error
    mod.OperationalError = Error
    mod.InterfaceError = Error
    mod.connect = connect
    monkeypatch.setitem(sys.modules, "pyodbc", mod)
    return calls


def install_fake_duckdb(monkeypatch):
    calls = []
    raw_log = []
    mod = types.ModuleType("duckdb")
    mod.__spec__ = importlib.machinery.ModuleSpec("duckdb", None)

    class Error(Exception):
        pass

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeDuckdbRaw(raw_log)

    mod.Error = Error
    mod.DatabaseError = Error
    mod.OperationalError = Error
    mod.connect = connect
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return calls, raw_log


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_sqlserver_connect_call(monkeypatch):
    calls = install_fake_pyodbc(monkeypatch)
    target = make_target("sqlserver", {"server": "s", "user": "u", "password": "p"})
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == (
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER=s,1433;DATABASE=db1;"
            "Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",
        )
        assert kwargs == {"timeout": 9}
    finally:
        close_quietly(conn)


def test_fabric_service_principal_connection_string(monkeypatch):
    calls = install_fake_pyodbc(monkeypatch)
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
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert len(args) == 1
        assert args[0] == (
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;"
            "Encrypt=no;TrustServerCertificate=yes;"
            "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k"
        )
        assert kwargs == {"timeout": 9}
    finally:
        close_quietly(conn)


def test_synapse_default_auth_connection_string(monkeypatch):
    calls = install_fake_pyodbc(monkeypatch)
    target = make_target(
        "synapse", {"server": "y", "authentication": "ActiveDirectoryDefault"}
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert len(args) == 1
        conn_str = args[0]
        assert conn_str.endswith(";Authentication=ActiveDirectoryDefault")
        assert "UID=" not in conn_str
    finally:
        close_quietly(conn)


def test_duckdb_connect_and_extensions(monkeypatch):
    calls, raw_log = install_fake_duckdb(monkeypatch)
    target = make_target(
        "duckdb", {"path": ":memory:", "extensions": ["json", "icu"]}
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {"database": ":memory:", "read_only": False}
        assert raw_log[:4] == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]
        assert field(conn, "adapter_type") == "duckdb"
    finally:
        close_quietly(conn)