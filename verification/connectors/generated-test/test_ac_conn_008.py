# hotdocs-criterion: sha256:c95bf64dc56fa5d295284ca495106829549a78b5e8f27319bb54952553ac6b30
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


def make_target(adapter_type, credentials):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema="s",
        database="db1",
        threads=4,
        credentials=dict(credentials),
    )


class RawCursor:
    def __init__(self, raw):
        self.raw = raw
        self.description = None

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
        self.closed = False
        self.description = None

    def cursor(self):
        return RawCursor(self)

    def execute(self, sql, *args, **kwargs):
        self.statements.append(sql)
        return self

    def fetchall(self):
        return []

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


class SnowflakeRawConnection(RawConnection):
    def __init__(self):
        self.autocommit_calls = []
        self.statements = []
        self.closed = False
        self.description = None

    def autocommit(self, value):
        self.autocommit_calls.append(value)


class Recorder:
    def __init__(self, raw_cls=RawConnection):
        self.raw_cls = raw_cls
        self.calls = []
        self.raws = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        raw = self.raw_cls()
        self.raws.append(raw)
        return raw


def _module(name, **attrs):
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    return mod


@pytest.fixture
def drivers(monkeypatch):
    fakes = {}

    # postgres
    pg = Recorder()
    fakes["psycopg"] = pg
    monkeypatch.setitem(sys.modules, "psycopg", _module("psycopg", connect=pg))

    # redshift
    rs = Recorder()
    fakes["redshift_connector"] = rs
    monkeypatch.setitem(
        sys.modules, "redshift_connector", _module("redshift_connector", connect=rs)
    )

    # snowflake
    sf = Recorder(SnowflakeRawConnection)
    fakes["snowflake.connector"] = sf
    sf_connector = _module("snowflake.connector", connect=sf)
    sf_pkg = _module("snowflake", connector=sf_connector)
    sf_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "snowflake", sf_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", sf_connector)

    # databricks
    db = Recorder()
    fakes["databricks.sql"] = db
    db_sql = _module("databricks.sql", connect=db)
    db_pkg = _module("databricks", sql=db_sql)
    db_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "databricks", db_pkg)
    monkeypatch.setitem(sys.modules, "databricks.sql", db_sql)

    # oracle
    ora = Recorder()
    fakes["oracledb"] = ora
    monkeypatch.setitem(sys.modules, "oracledb", _module("oracledb", connect=ora))

    # bigquery
    bq_calls = []
    fakes["bigquery"] = bq_calls

    class Client:
        def __init__(self, *args, **kwargs):
            bq_calls.append(("Client", args, kwargs))

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            bq_calls.append(("from_service_account_json", args, kwargs))
            return object.__new__(cls)

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            bq_calls.append(("from_service_account_info", args, kwargs))
            return object.__new__(cls)

        def close(self):
            pass

    bq_mod = _module("google.cloud.bigquery", Client=Client)
    cloud_pkg = _module("google.cloud", bigquery=bq_mod)
    cloud_pkg.__path__ = []
    google_pkg = _module("google", cloud=cloud_pkg)
    google_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud_pkg)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bq_mod)

    return fakes


def _close(conn):
    close = getattr(conn, "close", None)
    if callable(close):
        close()


def test_postgres_connect_kwargs(drivers):
    target = make_target(
        "postgres", {"host": "h", "user": "u", "password": "p", "connect_timeout": 9}
    )
    conn = connectors.connect(target)
    rec = drivers["psycopg"]
    assert len(rec.calls) == 1
    args, kwargs = rec.calls[0]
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
    _close(conn)


def test_redshift_iam_connect_kwargs_and_autocommit(drivers):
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
    rec = drivers["redshift_connector"]
    assert len(rec.calls) == 1
    args, kwargs = rec.calls[0]
    assert args == ()
    assert kwargs == {
        "iam": True,
        "cluster_identifier": "c",
        "db_user": "d",
        "region": "r",
        "database": "db1",
        "timeout": 9,
    }
    assert rec.raws[0].autocommit is True
    _close(conn)


def test_snowflake_connect_kwargs(drivers):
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
    rec = drivers["snowflake.connector"]
    assert len(rec.calls) == 1
    args, kwargs = rec.calls[0]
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
    _close(conn)


def test_databricks_connect_kwargs(drivers):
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
    rec = drivers["databricks.sql"]
    assert len(rec.calls) == 1
    args, kwargs = rec.calls[0]
    assert args == ()
    assert kwargs == {
        "server_hostname": "x.cloud",
        "http_path": "/sql",
        "client_id": "i",
        "client_secret": "s",
        "catalog": "db1",
    }
    _close(conn)


def test_oracle_connect_kwargs(drivers):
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
    rec = drivers["oracledb"]
    assert len(rec.calls) == 1
    args, kwargs = rec.calls[0]
    assert args == ()
    assert kwargs == {
        "user": "u",
        "password": "p",
        "dsn": "o:1521/S",
        "tcp_connect_timeout": 9,
    }
    _close(conn)


def test_bigquery_client_calls(drivers):
    calls = drivers["bigquery"]

    conn = connectors.connect(
        make_target(
            "bigquery",
            {
                "project": "P",
                "location": "EU",
                "method": "service-account",
                "keyfile": "/k.json",
                "connect_timeout": 9,
            },
        )
    )
    assert calls == [
        ("from_service_account_json", ("/k.json",), {"project": "P", "location": "EU"})
    ]
    _close(conn)

    del calls[:]
    conn = connectors.connect(
        make_target(
            "bigquery",
            {
                "project": "P",
                "method": "service-account-json",
                "keyfile_json": {"k": 1},
                "connect_timeout": 9,
            },
        )
    )
    assert calls == [
        ("from_service_account_info", ({"k": 1},), {"project": "P", "location": None})
    ]
    _close(conn)

    del calls[:]
    conn = connectors.connect(
        make_target("bigquery", {"project": "P", "connect_timeout": 9})
    )
    assert calls == [("Client", (), {"project": "P", "location": None})]
    _close(conn)