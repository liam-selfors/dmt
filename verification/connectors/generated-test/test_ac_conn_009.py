# hotdocs-criterion: sha256:4ca374111238a5cdb06ce312a80b423c97c77d0fcc9c6856764426ce8bb8dad9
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


class FakeCursor:
    def __init__(self, raw):
        self.raw = raw
        self.description = None

    def execute(self, sql, *args, **kwargs):
        self.raw.cursor_executed.append(sql)
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeRaw:
    def __init__(self):
        self.executed = []
        self.cursor_executed = []
        self.autocommit = False
        self.closed = False

    def execute(self, sql, *args, **kwargs):
        self.executed.append(sql)
        return self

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

    def fetchall(self):
        return []


def make_fake_driver(monkeypatch, name):
    calls = []
    raws = []
    mod = types.ModuleType(name)

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raw = FakeRaw()
        raws.append(raw)
        return raw

    mod.connect = connect

    class Error(Exception):
        pass

    mod.Error = Error
    mod.DatabaseError = Error
    mod.OperationalError = Error
    mod.InterfaceError = Error
    monkeypatch.setitem(sys.modules, name, mod)
    return calls, raws


def make_target(adapter_type, creds):
    credentials = dict(creds)
    credentials["database"] = "db1"
    credentials["connect_timeout"] = 9
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database="db1",
        threads=4,
        credentials=credentials,
    )


def test_sqlserver_user_password(monkeypatch, tmp_path):
    calls, _ = make_fake_driver(monkeypatch, "pyodbc")
    target = make_target("sqlserver", {"server": "s", "user": "u", "password": "p"})
    connectors.connect(target, repo_root=str(tmp_path))
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=s,1433;DATABASE=db1;"
        "Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",
    )
    assert kwargs == {"timeout": 9}


def test_fabric_service_principal(monkeypatch, tmp_path):
    calls, _ = make_fake_driver(monkeypatch, "pyodbc")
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
    connectors.connect(target, repo_root=str(tmp_path))
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=f,1444;DATABASE=db1;"
        "Encrypt=no;TrustServerCertificate=yes;"
        "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k",
    )
    assert kwargs == {"timeout": 9}


def test_synapse_active_directory_default(monkeypatch, tmp_path):
    calls, _ = make_fake_driver(monkeypatch, "pyodbc")
    target = make_target(
        "synapse", {"server": "y", "authentication": "ActiveDirectoryDefault"}
    )
    connectors.connect(target, repo_root=str(tmp_path))
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1
    conn = args[0]
    assert conn.endswith(";Authentication=ActiveDirectoryDefault")
    assert "UID=" not in conn
    assert kwargs == {"timeout": 9}


def test_duckdb_extensions(monkeypatch, tmp_path):
    calls, raws = make_fake_driver(monkeypatch, "duckdb")
    target = make_target("duckdb", {"path": ":memory:", "extensions": ["json", "icu"]})
    connectors.connect(target, repo_root=str(tmp_path))
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ()
    assert kwargs == {"database": ":memory:", "read_only": False}
    assert len(raws) == 1
    raw = raws[0]
    ext_stmts = [s for s in raw.executed if s.startswith("INSTALL ") or s.startswith("LOAD ")]
    assert ext_stmts == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]