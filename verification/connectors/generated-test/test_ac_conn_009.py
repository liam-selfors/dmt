# hotdocs-criterion: sha256:dc51bfa7f638fb5b82fa1062516639e8f3b71e5ce3d5822ef22f2f4a41ac9b62
import sys
import types
from dataclasses import dataclass, field as dc_field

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


def make_target(adapter_type, credentials, schema="dbo"):
    creds = dict(credentials)
    creds["database"] = "db1"
    creds["connect_timeout"] = 9
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database="db1",
        threads=4,
        credentials=creds,
    )


class FakeCursor:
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

    def close(self):
        pass


class FakePyodbcConnection:
    def __init__(self):
        self.autocommit = False
        self.timeout = 0
        self.executed = []

    def cursor(self):
        return FakeCursor(self.executed)

    def execute(self, sql, *params):
        self.executed.append(sql)
        return FakeCursor(self.executed)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def install_fake_pyodbc(monkeypatch):
    calls = []
    mod = types.ModuleType("pyodbc")

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakePyodbcConnection()

    mod.connect = connect
    mod.Error = Exception
    mod.DatabaseError = Exception
    mod.OperationalError = Exception
    mod.InterfaceError = Exception
    monkeypatch.setitem(sys.modules, "pyodbc", mod)
    return calls


class FakeDuckdbConnection:
    def __init__(self):
        self.executed = []
        self.description = None

    def execute(self, sql, *params):
        self.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def cursor(self):
        return self

    def close(self):
        pass


def install_fake_duckdb(monkeypatch):
    calls = []
    raws = []
    mod = types.ModuleType("duckdb")

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raw = FakeDuckdbConnection()
        raws.append(raw)
        return raw

    mod.connect = connect
    mod.Error = Exception
    mod.IOException = Exception
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return calls, raws


def _close(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_sqlserver_user_password_connection_string(monkeypatch):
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
        _close(conn)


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
        assert args == (
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;"
            "Encrypt=no;TrustServerCertificate=yes;"
            "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k",
        )
        assert kwargs == {"timeout": 9}
    finally:
        _close(conn)


def test_synapse_ad_default_connection_string(monkeypatch):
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
        assert kwargs == {"timeout": 9}
    finally:
        _close(conn)


def test_duckdb_connect_and_extensions(monkeypatch):
    calls, raws = install_fake_duckdb(monkeypatch)
    target = make_target(
        "duckdb", {"path": ":memory:", "extensions": ["json", "icu"]}, schema="main"
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {"database": ":memory:", "read_only": False}
        assert len(raws) == 1
        ext_stmts = [
            s for s in raws[0].executed
            if isinstance(s, str) and s.strip().upper().startswith(("INSTALL", "LOAD"))
        ]
        assert ext_stmts == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]
    finally:
        _close(conn)