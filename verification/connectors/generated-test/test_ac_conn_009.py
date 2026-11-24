# hotdocs-criterion: sha256:7d0aa69e008fc773039ba32f75567db11e42a5fb1ace5d69022102b4dad461c8
import dataclasses
import importlib.machinery
import sys
import types

import pytest

import connectors


ODBC_PREFIX = "DRIVER={ODBC Driver 18 for SQL Server};"


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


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


def make_module(name):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None)
    return mod


class FakeCursor:
    def __init__(self, raw):
        self.raw = raw
        self.description = None

    def execute(self, sql, *args, **kwargs):
        self.raw.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


class FakeRaw:
    def __init__(self):
        self.executed = []
        self.autocommit = False
        self.description = None

    def execute(self, sql, *args, **kwargs):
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
        pass


@pytest.fixture
def fake_pyodbc(monkeypatch):
    calls = []
    mod = make_module("pyodbc")

    class Error(Exception):
        pass

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeRaw()

    mod.Error = Error
    mod.connect = connect
    monkeypatch.setitem(sys.modules, "pyodbc", mod)
    return calls


@pytest.fixture
def fake_duckdb(monkeypatch):
    calls = []
    raws = []
    mod = make_module("duckdb")

    class Error(Exception):
        pass

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raw = FakeRaw()
        raws.append(raw)
        return raw

    mod.Error = Error
    mod.connect = connect
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return calls, raws


def do_connect(target, tmp_path):
    conn = connectors.connect(target, repo_root=str(tmp_path))
    try:
        conn.close()
    except Exception:
        pass


def test_sqlserver_connection_string(fake_pyodbc, tmp_path):
    target = make_target("sqlserver", {"server": "s", "user": "u", "password": "p"})
    do_connect(target, tmp_path)
    assert len(fake_pyodbc) >= 1
    args, kwargs = fake_pyodbc[0]
    assert args == (
        ODBC_PREFIX
        + "SERVER=s,1433;DATABASE=db1;Encrypt=yes;TrustServerCertificate=no;UID=u;PWD=p",
    )
    assert kwargs == {"timeout": 9}


def test_fabric_service_principal(fake_pyodbc, tmp_path):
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
    do_connect(target, tmp_path)
    assert len(fake_pyodbc) >= 1
    args, kwargs = fake_pyodbc[0]
    assert args[0] == (
        ODBC_PREFIX
        + "SERVER=f,1444;DATABASE=db1;Encrypt=no;TrustServerCertificate=yes;"
        + "Authentication=ActiveDirectoryServicePrincipal;UID=c;PWD=k"
    )
    assert kwargs == {"timeout": 9}


def test_synapse_ad_default(fake_pyodbc, tmp_path):
    target = make_target(
        "synapse", {"server": "y", "authentication": "ActiveDirectoryDefault"}
    )
    do_connect(target, tmp_path)
    assert len(fake_pyodbc) >= 1
    args, kwargs = fake_pyodbc[0]
    conn_str = args[0]
    assert conn_str.endswith(";Authentication=ActiveDirectoryDefault")
    assert "UID=" not in conn_str


def test_duckdb_extensions(fake_duckdb, tmp_path):
    calls, raws = fake_duckdb
    target = make_target("duckdb", {"path": ":memory:", "extensions": ["json", "icu"]})
    do_connect(target, tmp_path)
    assert len(calls) >= 1
    args, kwargs = calls[0]
    assert args == ()
    assert kwargs == {"database": ":memory:", "read_only": False}
    assert len(raws) >= 1
    ext_stmts = [
        s for s in raws[0].executed
        if isinstance(s, str) and (s.startswith("INSTALL") or s.startswith("LOAD"))
    ]
    assert ext_stmts == ["INSTALL json", "LOAD json", "INSTALL icu", "LOAD icu"]