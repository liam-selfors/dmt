# hotdocs-criterion: sha256:47f4130bffed9faeeda1844989e8b05e1314a55ccdd889f96f47483a4ee09621
import sys
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict = dc_field(default_factory=dict)

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)


def make_target(adapter_type, credentials, database="db1"):
    creds = dict(credentials)
    creds.setdefault("connect_timeout", 9)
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
    description = None
    rowcount = 0

    def execute(self, *args, **kwargs):
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return (1,)

    def fetchmany(self, *args, **kwargs):
        return []

    def close(self):
        pass

    def __iter__(self):
        return iter([])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RecordingRaw:
    def __init__(self):
        self.autocommit = False
        self.events = []

    def cursor(self, *args, **kwargs):
        self.events.append("cursor")
        return FakeCursor()

    def execute(self, *args, **kwargs):
        self.events.append(("execute", args, kwargs))
        return FakeCursor()

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def begin(self):
        self.events.append("begin")

    def close(self):
        self.events.append("close")


class SnowflakeRaw:
    def __init__(self):
        self.events = []
        self.autocommit_calls = []

    def autocommit(self, value):
        self.autocommit_calls.append(value)

    def cursor(self, *args, **kwargs):
        return FakeCursor()

    def execute_string(self, *args, **kwargs):
        return []

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


def make_connect(calls, raw_factory=RecordingRaw):
    def connect(*args, **kwargs):
        raw = raw_factory()
        calls.append({"args": args, "kwargs": kwargs, "raw": raw})
        return raw

    return connect


def install_module(monkeypatch, dotted, module):
    parts = dotted.split(".")
    parent = None
    for i in range(len(parts)):
        name = ".".join(parts[: i + 1])
        if i == len(parts) - 1:
            mod = module
        else:
            mod = types.ModuleType(name)
            mod.__path__ = []
        monkeypatch.setitem(sys.modules, name, mod)
        if parent is not None:
            setattr(parent, parts[i], mod)
        parent = mod


def fake_driver(monkeypatch, dotted, calls, raw_factory=RecordingRaw):
    mod = types.ModuleType(dotted)
    mod.connect = make_connect(calls, raw_factory)
    install_module(monkeypatch, dotted, mod)
    return mod


def test_postgres_driver_call(monkeypatch):
    calls = []
    fake_driver(monkeypatch, "psycopg", calls)
    target = make_target("postgres", {"host": "h", "user": "u", "password": "p"})
    connectors.connect(target)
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


def test_redshift_iam_driver_call(monkeypatch):
    calls = []
    fake_driver(monkeypatch, "redshift_connector", calls)
    target = make_target(
        "redshift",
        {"iam": True, "cluster_identifier": "c", "db_user": "d", "region": "r"},
    )
    connectors.connect(target)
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


def test_snowflake_driver_call(monkeypatch):
    calls = []
    fake_driver(monkeypatch, "snowflake.connector", calls, SnowflakeRaw)
    target = make_target(
        "snowflake",
        {"account": "a", "user": "u", "private_key_path": "/k.p8", "role": "R"},
    )
    connectors.connect(target)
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


def test_databricks_driver_call(monkeypatch):
    calls = []
    fake_driver(monkeypatch, "databricks.sql", calls)
    target = make_target(
        "databricks",
        {"host": "x.cloud", "http_path": "/sql", "client_id": "i", "client_secret": "s"},
    )
    connectors.connect(target)
    assert len(calls) == 1
    assert calls[0]["args"] == ()
    assert calls[0]["kwargs"] == {
        "server_hostname": "x.cloud",
        "http_path": "/sql",
        "client_id": "i",
        "client_secret": "s",
        "catalog": "db1",
    }


def test_oracle_driver_call(monkeypatch):
    calls = []
    fake_driver(monkeypatch, "oracledb", calls)
    target = make_target(
        "oracle", {"user": "u", "password": "p", "host": "o", "service_name": "S"}
    )
    connectors.connect(target)
    assert len(calls) == 1
    assert calls[0]["args"] == ()
    assert calls[0]["kwargs"] == {
        "user": "u",
        "password": "p",
        "dsn": "o:1521/S",
        "tcp_connect_timeout": 9,
    }


class FakeQueryJob:
    def result(self, *args, **kwargs):
        return []


def install_bigquery(monkeypatch, calls):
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
            return FakeQueryJob()

        def close(self):
            pass

    mod = types.ModuleType("google.cloud.bigquery")
    mod.Client = Client
    mod.QueryJobConfig = lambda *a, **k: types.SimpleNamespace(**k)
    mod.ScalarQueryParameter = lambda *a, **k: (a, k)
    install_module(monkeypatch, "google.cloud.bigquery", mod)
    return mod


def test_bigquery_driver_calls(monkeypatch):
    calls = []
    install_bigquery(monkeypatch, calls)

    connectors.connect(
        make_target(
            "bigquery",
            {"project": "P", "location": "EU", "method": "service-account", "keyfile": "/k.json"},
        )
    )
    assert calls == [
        ("from_service_account_json", ("/k.json",), {"project": "P", "location": "EU"})
    ]

    del calls[:]
    connectors.connect(
        make_target(
            "bigquery",
            {"project": "P", "method": "service-account-json", "keyfile_json": {"k": 1}},
        )
    )
    assert calls == [
        ("from_service_account_info", ({"k": 1},), {"project": "P", "location": None})
    ]

    del calls[:]
    connectors.connect(make_target("bigquery", {"project": "P"}))
    assert calls == [("Client", (), {"project": "P", "location": None})]