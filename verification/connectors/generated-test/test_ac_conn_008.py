# hotdocs-criterion: sha256:2d8b83266b125698086e393305e31c9db696dc16dd5ea3173da0b50399cdb3f9
import importlib.machinery
import sys
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)


class FakeCursor:
    def __init__(self):
        self.description = None
        self.rowcount = 0
        self.executed = []

    def execute(self, sql, *args, **kwargs):
        self.executed.append((sql, args, kwargs))
        self.description = None
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        pass


class RawConn:
    def __init__(self):
        self.autocommit = None
        self.calls = []

    def cursor(self):
        self.calls.append("cursor")
        return FakeCursor()

    def execute(self, *args, **kwargs):
        self.calls.append(("execute", args, kwargs))
        return FakeCursor()

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")


class SnowflakeRawConn(RawConn):
    def __init__(self):
        RawConn.__init__(self)
        self.autocommit_calls = []
        # replace attribute with method behavior
        del self.autocommit

    def autocommit(self, value):
        self.autocommit_calls.append(value)


def make_module(monkeypatch, name, **attrs):
    module = types.ModuleType(name)
    module.__spec__ = importlib.machinery.ModuleSpec(name, None)
    module.__path__ = []
    for key, value in attrs.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def make_recorder(raw_factory=RawConn):
    calls = []
    raws = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        raw = raw_factory()
        raws.append(raw)
        return raw

    return connect, calls, raws


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_postgres_driver_call(monkeypatch):
    connect, calls, raws = make_recorder()
    make_module(monkeypatch, "psycopg", connect=connect)
    target = TargetConfig(
        type="postgres",
        schema="public",
        database="db1",
        credentials={"host": "h", "user": "u", "password": "p", "connect_timeout": 9},
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {
            "host": "h",
            "port": 5432,
            "user": "u",
            "password": "p",
            "dbname": "db1",
            "application_name": "dmt",
            "connect_timeout": 9,
            "autocommit": True,
        }
    finally:
        close_quietly(conn)


def test_redshift_iam_driver_call(monkeypatch):
    connect, calls, raws = make_recorder()
    make_module(monkeypatch, "redshift_connector", connect=connect)
    target = TargetConfig(
        type="redshift",
        schema="public",
        database="db1",
        credentials={
            "iam": True,
            "cluster_identifier": "c",
            "db_user": "d",
            "region": "r",
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {
            "iam": True,
            "cluster_identifier": "c",
            "db_user": "d",
            "region": "r",
            "database": "db1",
            "timeout": 9,
        }
        assert raws[0].autocommit is True
    finally:
        close_quietly(conn)


def test_snowflake_driver_call(monkeypatch):
    connect, calls, raws = make_recorder(SnowflakeRawConn)
    connector_mod = make_module(monkeypatch, "snowflake.connector", connect=connect)
    make_module(monkeypatch, "snowflake", connector=connector_mod)
    target = TargetConfig(
        type="snowflake",
        schema="PUBLIC",
        database="db1",
        credentials={
            "account": "a",
            "user": "u",
            "private_key_path": "/k.p8",
            "role": "R",
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {
            "account": "a",
            "user": "u",
            "private_key_file": "/k.p8",
            "role": "R",
            "database": "db1",
            "login_timeout": 9,
            "autocommit": True,
            "session_parameters": {"QUERY_TAG": "dmt"},
        }
    finally:
        close_quietly(conn)


def test_databricks_driver_call(monkeypatch):
    connect, calls, raws = make_recorder()
    sql_mod = make_module(monkeypatch, "databricks.sql", connect=connect)
    make_module(monkeypatch, "databricks", sql=sql_mod)
    target = TargetConfig(
        type="databricks",
        schema="default",
        database="db1",
        credentials={
            "host": "x.cloud",
            "http_path": "/sql",
            "client_id": "i",
            "client_secret": "s",
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {
            "server_hostname": "x.cloud",
            "http_path": "/sql",
            "client_id": "i",
            "client_secret": "s",
            "catalog": "db1",
        }
    finally:
        close_quietly(conn)


def test_oracle_driver_call(monkeypatch):
    connect, calls, raws = make_recorder()
    make_module(monkeypatch, "oracledb", connect=connect)
    target = TargetConfig(
        type="oracle",
        schema="APP",
        database="db1",
        credentials={
            "user": "u",
            "password": "p",
            "host": "o",
            "service_name": "S",
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == ()
        assert kwargs == {
            "user": "u",
            "password": "p",
            "dsn": "o:1521/S",
            "tcp_connect_timeout": 9,
        }
    finally:
        close_quietly(conn)


def install_bigquery(monkeypatch):
    log = []

    class Client:
        def __init__(self, *args, **kwargs):
            log.append(("Client", args, kwargs))
            self.calls = []

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            log.append(("from_service_account_json", args, kwargs))
            inst = object.__new__(cls)
            inst.calls = []
            return inst

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            log.append(("from_service_account_info", args, kwargs))
            inst = object.__new__(cls)
            inst.calls = []
            return inst

        def query(self, *args, **kwargs):
            raise AssertionError("query not expected")

        def close(self):
            pass

    bq_mod = make_module(monkeypatch, "google.cloud.bigquery", Client=Client)
    cloud_mod = make_module(monkeypatch, "google.cloud", bigquery=bq_mod)
    make_module(monkeypatch, "google", cloud=cloud_mod)
    return log


def test_bigquery_driver_calls(monkeypatch):
    log = install_bigquery(monkeypatch)

    target1 = TargetConfig(
        type="bigquery",
        schema="ds",
        database="db1",
        credentials={
            "project": "P",
            "location": "EU",
            "method": "service-account",
            "keyfile": "/k.json",
            "connect_timeout": 9,
        },
    )
    conn1 = connectors.connect(target1)
    close_quietly(conn1)
    assert log == [("from_service_account_json", ("/k.json",), {"project": "P", "location": "EU"})]

    del log[:]
    target2 = TargetConfig(
        type="bigquery",
        schema="ds",
        database="db1",
        credentials={
            "project": "P",
            "method": "service-account-json",
            "keyfile_json": {"k": 1},
            "connect_timeout": 9,
        },
    )
    conn2 = connectors.connect(target2)
    close_quietly(conn2)
    assert log == [("from_service_account_info", ({"k": 1},), {"project": "P", "location": None})]

    del log[:]
    target3 = TargetConfig(
        type="bigquery",
        schema="ds",
        database="db1",
        credentials={"project": "P", "connect_timeout": 9},
    )
    conn3 = connectors.connect(target3)
    close_quietly(conn3)
    assert log == [("Client", (), {"project": "P", "location": None})]