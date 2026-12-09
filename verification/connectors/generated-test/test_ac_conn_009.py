# hotdocs-criterion: sha256:28aef380ea5969c258817e616a5b4667a8e70c364b99f11457108d61b9cc5c35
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


def make_target(adapter_type, credentials):
    creds = dict(credentials)
    creds["database"] = "db1"
    creds["connect_timeout"] = 9
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="dbo",
        database="db1",
        threads=4,
        credentials=creds,
    )


class FakeCursor:
    def __init__(self, raw):
        self._raw = raw
        self.description = None

    def execute(self, sql, *params):
        self._raw.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakePyodbcRaw:
    def __init__(self):
        self.autocommit = False
        self.timeout = 0
        self.executed = []

    def cursor(self):
        return FakeCursor(self)

    def execute(self, sql, *params):
        self.executed.append(sql)
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def install_fake_pyodbc(monkeypatch):
    calls = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakePyodbcRaw()

    mod = types.ModuleType("pyodbc")
    mod.connect = connect
    mod.Error = Exception
    monkeypatch.setitem(sys.modules, "pyodbc", mod)
    return calls


class FakeDuckRaw:
    def __init__(self):
        self.executed = []
        self.description = None

    def execute(self, sql, params=None):
        self.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def cursor(self):
        raise AssertionError("raw.cursor() must not be used for duckdb")

    def close(self):
        pass


def install_fake_duckdb(monkeypatch):
    calls = []
    raws = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raw = FakeDuckRaw()
        raws.append(raw)
        return raw

    mod = types.ModuleType("duckdb")
    mod.connect = connect
    mod.Error = Exception
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return calls, raws


def safe_close(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_sqlserver_user_password(monkeypatch):
    calls = install_fake_pyodbc(monkeypatch)
    target = make_target("sqlserver", {"server": "s", "user": "u", "password": "p"})
    conn = connectors.connect(target)
    safe_close(conn)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=s,1433;DATABASE=db1;"
        "Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",
    )
    assert kwargs == {"timeout": 9}


def test_fabric_service_principal(monkeypatch):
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
    safe_close(conn)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1
    assert args[0] == (
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;"
        "Encrypt=no;TrustServerCertificate=yes;"
        "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k"
    )
    assert kwargs == {"timeout": 9}


def test_synapse_active_directory_default(monkeypatch):
    calls = install_fake_pyodbc(monkeypatch)
    target = make_target(
        "synapse", {"server": "y", "authentication": "ActiveDirectoryDefault"}
    )
    conn = connectors.connect(target)
    safe_close(conn)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1
    conn_str = args[0]
    assert conn_str.endswith(";Authentication=ActiveDirectoryDefault")
    assert "UID=" not in conn_str


def test_duckdb_extensions(monkeypatch):
    calls, raws = install_fake_duckdb(monkeypatch)
    target = make_target("duckdb", {"path": ":memory:", "extensions": ["json", "icu"]})
    conn = connectors.connect(target)
    safe_close(conn)
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ()
    assert kwargs == {"database": ":memory:", "read_only": False}
    assert len(raws) == 1
    ext_stmts = [
        s for s in raws[0].executed
        if s.strip().upper().startswith("INSTALL") or s.strip().upper().startswith("LOAD")
    ]
    assert ext_stmts == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]