# hotdocs-criterion: sha256:13f2e9bf55af35ffb6e1814443827ec43b36c07db2531a849a23f5492b5af0d0
import sys
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


@dataclass
class FakeTarget:
    profile_name: str = "p"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __contains__(self, key):
        return hasattr(self, key)


def make_target(adapter_type, credentials, database="db1"):
    return FakeTarget(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


class FakeCursor:
    def __init__(self):
        self.description = [("x", None, None, None, None, None, None)]
        self.rowcount = 1

    def execute(self, sql, params=None, *args, **kwargs):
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
        return False


class RecordingRaw:
    def __init__(self):
        self.autocommit = None
        self.calls = []

    def cursor(self, *args, **kwargs):
        self.calls.append(("cursor",))
        return FakeCursor()

    def commit(self):
        self.calls.append(("commit",))

    def rollback(self):
        self.calls.append(("rollback",))

    def close(self):
        self.calls.append(("close",))

    def execute(self, *args, **kwargs):
        self.calls.append(("execute", args))
        return FakeCursor()


class SnowflakeRaw(RecordingRaw):
    def __init__(self):
        self.calls = []
        self.autocommit_calls = []

    def autocommit(self, value):
        self.autocommit_calls.append(value)


def make_connect_module(name, recorder, raw_factory=RecordingRaw):
    mod = types.ModuleType(name)

    def connect(*args, **kwargs):
        raw = raw_factory()
        recorder.append({"args": args, "kwargs": kwargs, "raw": raw})
        return raw

    mod.connect = connect
    return mod


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_postgres_driver_call(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "psycopg", make_connect_module("psycopg", calls))
    target = make_target(
        "postgres",
        {"host": "h", "user": "u", "password": "p", "connect_timeout": 9},
    )
    conn = connectors.connect(target)
    try:
        assert len(calls) == 1
        assert calls[0]["args"] == ()
        assert calls[0]["kwargs"] == {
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
    calls = []
    monkeypatch.setitem(
        sys.modules, "redshift_connector", make_connect_module("redshift_connector", calls)
    )
    target = make_target(
        "redshift",
        {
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
        assert calls[0]["args"] == ()
        assert calls[0]["kwargs"] == {
            "iam": True,
            "cluster_identifier": "c",
            "db_user": "d",
            "region": "r",
            "database": "db1",
            "timeout": 9,
        }
        assert calls[0]["raw"].autocommit is True
    finally:
        close_quietly(conn)


def test_snowflake_driver_call(monkeypatch):
    calls = []
    pkg = types.ModuleType("snowflake")
    sub = make_connect_module("snowflake.connector", calls, SnowflakeRaw)
    pkg.connector = sub
    pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "snowflake", pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", sub)
    target = make_target(
        "snowflake",
        {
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
        assert calls[0]["args"] == ()
        assert calls[0]["kwargs"] == {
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
    calls = []
    pkg = types.ModuleType("databricks")
    sub = make_connect_module("databricks.sql", calls)
    pkg.sql = sub
    pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "databricks", pkg)
    monkeypatch.setitem(sys.modules, "databricks.sql", sub)
    target = make_target(
        "databricks",
        {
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
        assert calls[0]["args"] == ()
        assert calls[0]["kwargs"] == {
            "server_hostname": "x.cloud",
            "http_path": "/sql",
            "client_id": "i",
            "client_secret": "s",
            "catalog": "db1",
        }
    finally:
        close_quietly(conn)


def test_oracle_driver_call(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "oracledb", make_connect_module("oracledb", calls))
    target = make_target(
        "oracle",
        {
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
        assert calls[0]["args"] == ()
        assert calls[0]["kwargs"] == {
            "user": "u",
            "password": "p",
            "dsn": "o:1521/S",
            "tcp_connect_timeout": 9,
        }
    finally:
        close_quietly(conn)


def make_bigquery_modules(calls):
    class Client:
        def __init__(self, *args, **kwargs):
            calls.append(("Client", args, kwargs))

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            calls.append(("from_service_account_json", args, kwargs))
            return object.__new__(cls)

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            calls.append(("from_service_account_info", args, kwargs))
            return object.__new__(cls)

        def query(self, *args, **kwargs):
            raise AssertionError("query not expected")

        def close(self):
            pass

    google = types.ModuleType("google")
    google.__path__ = []
    cloud = types.ModuleType("google.cloud")
    cloud.__path__ = []
    bigquery = types.ModuleType("google.cloud.bigquery")
    bigquery.Client = Client
    google.cloud = cloud
    cloud.bigquery = bigquery
    return google, cloud, bigquery


def test_bigquery_driver_calls(monkeypatch):
    calls = []
    google, cloud, bigquery = make_bigquery_modules(calls)
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bigquery)

    t1 = make_target(
        "bigquery",
        {
            "project": "P",
            "location": "EU",
            "method": "service-account",
            "keyfile": "/k.json",
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(t1)
    close_quietly(conn)
    assert calls == [
        ("from_service_account_json", ("/k.json",), {"project": "P", "location": "EU"})
    ]

    del calls[:]
    t2 = make_target(
        "bigquery",
        {
            "project": "P",
            "method": "service-account-json",
            "keyfile_json": {"k": 1},
            "connect_timeout": 9,
        },
    )
    conn = connectors.connect(t2)
    close_quietly(conn)
    assert calls == [
        ("from_service_account_info", ({"k": 1},), {"project": "P", "location": None})
    ]

    del calls[:]
    t3 = make_target("bigquery", {"project": "P", "connect_timeout": 9})
    conn = connectors.connect(t3)
    close_quietly(conn)
    assert calls == [("Client", (), {"project": "P", "location": None})]