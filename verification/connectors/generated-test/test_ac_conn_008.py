# hotdocs-criterion: sha256:95a085a44343a96c92708cff6c7933f8349da9e54fe0f0ddbda460c06c79331c
import copy
import dataclasses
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
    creds.setdefault("connect_timeout", 9)
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="s",
        database=database,
        threads=4,
        credentials=creds,
    )


class FakeCursor:
    def __init__(self, raw):
        self.raw = raw
        self.description = None
        self.rowcount = 0

    def execute(self, sql, *args, **kwargs):
        self.raw.statements.append(sql)
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        pass


class RawConnection:
    def __init__(self):
        self.autocommit = None
        self.statements = []
        self.events = []
        self.description = None

    def cursor(self, *args, **kwargs):
        return FakeCursor(self)

    def execute(self, sql, *args, **kwargs):
        self.statements.append(sql)
        return self

    def fetchall(self):
        return []

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


class SnowflakeRawConnection:
    def __init__(self):
        self.statements = []
        self.events = []
        self.autocommit_calls = []

    def autocommit(self, value):
        self.autocommit_calls.append(value)

    def cursor(self, *args, **kwargs):
        return FakeCursor(self)

    def execute(self, sql, *args, **kwargs):
        self.statements.append(sql)
        return self

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


def make_connect(calls, raws, raw_factory):
    def connect(*args, **kwargs):
        calls.append((copy.deepcopy(args), copy.deepcopy(kwargs)))
        raw = raw_factory()
        raws.append(raw)
        return raw

    return connect


def install_module(monkeypatch, dotted, **attrs):
    parts = dotted.split(".")
    parent = None
    for i in range(len(parts)):
        name = ".".join(parts[: i + 1])
        mod = types.ModuleType(name)
        if i < len(parts) - 1:
            mod.__path__ = []
        monkeypatch.setitem(sys.modules, name, mod)
        if parent is not None:
            setattr(parent, parts[i], mod)
        parent = mod
    for key, value in attrs.items():
        setattr(parent, key, value)
    return parent


def close_quietly(conn):
    try:
        conn.close()
    except Exception:
        pass


def test_postgres_connect_kwargs(monkeypatch):
    calls, raws = [], []
    install_module(monkeypatch, "psycopg", connect=make_connect(calls, raws, RawConnection))
    target = make_target("postgres", {"host": "h", "user": "u", "password": "p"})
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


def test_redshift_iam_connect_kwargs_and_autocommit(monkeypatch):
    calls, raws = [], []
    install_module(
        monkeypatch, "redshift_connector", connect=make_connect(calls, raws, RawConnection)
    )
    target = make_target(
        "redshift",
        {"iam": True, "cluster_identifier": "c", "db_user": "d", "region": "r"},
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
        assert len(raws) == 1
        assert raws[0].autocommit is True
    finally:
        close_quietly(conn)


def test_snowflake_connect_kwargs(monkeypatch):
    calls, raws = [], []
    install_module(
        monkeypatch,
        "snowflake.connector",
        connect=make_connect(calls, raws, SnowflakeRawConnection),
    )
    target = make_target(
        "snowflake",
        {"account": "a", "user": "u", "private_key_path": "/k.p8", "role": "R"},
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


def test_databricks_connect_kwargs(monkeypatch):
    calls, raws = [], []
    install_module(
        monkeypatch, "databricks.sql", connect=make_connect(calls, raws, RawConnection)
    )
    target = make_target(
        "databricks",
        {"host": "x.cloud", "http_path": "/sql", "client_id": "i", "client_secret": "s"},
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


def test_oracle_connect_kwargs(monkeypatch):
    calls, raws = [], []
    install_module(monkeypatch, "oracledb", connect=make_connect(calls, raws, RawConnection))
    target = make_target(
        "oracle", {"user": "u", "password": "p", "host": "o", "service_name": "S"}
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


def make_bigquery_module(monkeypatch):
    records = {"Client": [], "from_service_account_json": [], "from_service_account_info": []}

    class Client:
        def __init__(self, *args, **kwargs):
            records["Client"].append((copy.deepcopy(args), copy.deepcopy(kwargs)))

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            records["from_service_account_json"].append(
                (copy.deepcopy(args), copy.deepcopy(kwargs))
            )
            return RawConnection()

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            records["from_service_account_info"].append(
                (copy.deepcopy(args), copy.deepcopy(kwargs))
            )
            return RawConnection()

        def query(self, *args, **kwargs):
            raise AssertionError("no query expected during connect")

        def close(self):
            pass

    install_module(monkeypatch, "google.cloud.bigquery", Client=Client)
    return records


def test_bigquery_connect_calls(monkeypatch):
    records = make_bigquery_module(monkeypatch)

    conn = connectors.connect(
        make_target(
            "bigquery",
            {"project": "P", "location": "EU", "method": "service-account", "keyfile": "/k.json"},
            database="db1",
        )
    )
    close_quietly(conn)
    assert records["from_service_account_json"] == [
        (("/k.json",), {"project": "P", "location": "EU"})
    ]

    conn = connectors.connect(
        make_target(
            "bigquery",
            {"project": "P", "method": "service-account-json", "keyfile_json": {"k": 1}},
            database="db1",
        )
    )
    close_quietly(conn)
    assert records["from_service_account_info"] == [
        (({"k": 1},), {"project": "P", "location": None})
    ]

    conn = connectors.connect(make_target("bigquery", {"project": "P"}, database="db1"))
    close_quietly(conn)
    assert records["Client"] == [((), {"project": "P", "location": None})]

    assert len(records["from_service_account_json"]) == 1
    assert len(records["from_service_account_info"]) == 1