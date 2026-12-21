# hotdocs-criterion: sha256:865c6a2b45436c6b5cd4fcaab2c12fe4f227127ddd6c8746f8658a3c0cbf1de9
"""AC-CONN-008: connect calls each driver exactly as DriverCalls.md states."""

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

    def execute(self, sql, *args, **kwargs):
        self.raw.executed.append(sql)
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
        self.executed = []
        self.description = None
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def execute(self, sql, *args, **kwargs):
        self.executed.append(sql)
        return self

    def fetchall(self):
        return []

    def commit(self):
        pass

    def rollback(self):
        pass

    def begin(self):
        pass

    def close(self):
        self.closed = True


class SnowflakeRawConnection:
    def __init__(self):
        self.autocommit_calls = []
        self.executed = []
        self.closed = False

    def autocommit(self, value):
        self.autocommit_calls.append(value)

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def calls(monkeypatch):
    recorded = []

    def recorder(name, raw_factory):
        def connect(*args, **kwargs):
            raw = raw_factory()
            recorded.append({"name": name, "args": args, "kwargs": kwargs, "raw": raw})
            return raw

        return connect

    # psycopg
    psycopg = types.ModuleType("psycopg")
    psycopg.connect = recorder("psycopg", RawConnection)
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)

    # redshift_connector
    redshift = types.ModuleType("redshift_connector")
    redshift.connect = recorder("redshift_connector", RawConnection)
    monkeypatch.setitem(sys.modules, "redshift_connector", redshift)

    # snowflake.connector
    snowflake = types.ModuleType("snowflake")
    snowflake.__path__ = []
    snowflake_connector = types.ModuleType("snowflake.connector")
    snowflake_connector.connect = recorder("snowflake.connector", SnowflakeRawConnection)
    snowflake.connector = snowflake_connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", snowflake_connector)

    # databricks.sql
    databricks = types.ModuleType("databricks")
    databricks.__path__ = []
    databricks_sql = types.ModuleType("databricks.sql")
    databricks_sql.connect = recorder("databricks.sql", RawConnection)
    databricks.sql = databricks_sql
    monkeypatch.setitem(sys.modules, "databricks", databricks)
    monkeypatch.setitem(sys.modules, "databricks.sql", databricks_sql)

    # oracledb
    oracledb = types.ModuleType("oracledb")
    oracledb.connect = recorder("oracledb", RawConnection)
    monkeypatch.setitem(sys.modules, "oracledb", oracledb)

    # google.cloud.bigquery
    class Client:
        def __init__(self, *args, **kwargs):
            if not getattr(self, "_from_classmethod", False):
                recorded.append({"name": "Client", "args": args, "kwargs": kwargs, "raw": self})
            self.closed = False

        @classmethod
        def from_service_account_json(cls, *args, **kwargs):
            inst = cls.__new__(cls)
            inst._from_classmethod = True
            inst.closed = False
            recorded.append(
                {"name": "Client.from_service_account_json", "args": args, "kwargs": kwargs, "raw": inst}
            )
            return inst

        @classmethod
        def from_service_account_info(cls, *args, **kwargs):
            inst = cls.__new__(cls)
            inst._from_classmethod = True
            inst.closed = False
            recorded.append(
                {"name": "Client.from_service_account_info", "args": args, "kwargs": kwargs, "raw": inst}
            )
            return inst

        def close(self):
            self.closed = True

    google = types.ModuleType("google")
    google.__path__ = []
    google_cloud = types.ModuleType("google.cloud")
    google_cloud.__path__ = []
    bigquery = types.ModuleType("google.cloud.bigquery")
    bigquery.Client = Client
    google.cloud = google_cloud
    google_cloud.bigquery = bigquery
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", google_cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.bigquery", bigquery)

    return recorded


def run_connect(target):
    conn = connectors.connect(target)
    try:
        assert field(conn, "adapter_type") == target.type
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return conn


def only_call(calls, name):
    matching = [c for c in calls if c["name"] == name]
    assert len(matching) == 1, (name, calls)
    return matching[0]


def test_postgres_driver_call(calls):
    run_connect(make_target("postgres", {"host": "h", "user": "u", "password": "p"}))
    call = only_call(calls, "psycopg")
    assert call["args"] == ()
    assert call["kwargs"] == {
        "host": "h",
        "port": 5432,
        "user": "u",
        "password": "p",
        "dbname": "db1",
        "application_name": "dmt",
        "connect_timeout": 9,
        "autocommit": True,
    }


def test_redshift_iam_driver_call(calls):
    run_connect(
        make_target(
            "redshift",
            {"iam": True, "cluster_identifier": "c", "db_user": "d", "region": "r"},
        )
    )
    call = only_call(calls, "redshift_connector")
    assert call["args"] == ()
    assert call["kwargs"] == {
        "iam": True,
        "cluster_identifier": "c",
        "db_user": "d",
        "region": "r",
        "database": "db1",
        "timeout": 9,
    }
    assert call["raw"].autocommit is True


def test_snowflake_driver_call(calls):
    run_connect(
        make_target(
            "snowflake",
            {"account": "a", "user": "u", "private_key_path": "/k.p8", "role": "R"},
        )
    )
    call = only_call(calls, "snowflake.connector")
    assert call["args"] == ()
    assert call["kwargs"] == {
        "account": "a",
        "user": "u",
        "private_key_file": "/k.p8",
        "role": "R",
        "database": "db1",
        "login_timeout": 9,
        "autocommit": True,
        "session_parameters": {"QUERY_TAG": "dmt"},
    }


def test_databricks_driver_call(calls):
    run_connect(
        make_target(
            "databricks",
            {"host": "x.cloud", "http_path": "/sql", "client_id": "i", "client_secret": "s"},
        )
    )
    call = only_call(calls, "databricks.sql")
    assert call["args"] == ()
    assert call["kwargs"] == {
        "server_hostname": "x.cloud",
        "http_path": "/sql",
        "client_id": "i",
        "client_secret": "s",
        "catalog": "db1",
    }


def test_oracle_driver_call(calls):
    run_connect(
        make_target(
            "oracle",
            {"user": "u", "password": "p", "host": "o", "service_name": "S"},
        )
    )
    call = only_call(calls, "oracledb")
    assert call["args"] == ()
    assert call["kwargs"] == {
        "user": "u",
        "password": "p",
        "dsn": "o:1521/S",
        "tcp_connect_timeout": 9,
    }


def test_bigquery_service_account_driver_call(calls):
    run_connect(
        make_target(
            "bigquery",
            {"project": "P", "location": "EU", "method": "service-account", "keyfile": "/k.json"},
        )
    )
    call = only_call(calls, "Client.from_service_account_json")
    assert call["args"] == ("/k.json",)
    assert call["kwargs"] == {"project": "P", "location": "EU"}
    assert [c for c in calls if c["name"] == "Client"] == []


def test_bigquery_service_account_json_driver_call(calls):
    run_connect(
        make_target(
            "bigquery",
            {"project": "P", "method": "service-account-json", "keyfile_json": {"k": 1}},
        )
    )
    call = only_call(calls, "Client.from_service_account_info")
    assert call["args"] == ({"k": 1},)
    assert call["kwargs"] == {"project": "P", "location": None}
    assert [c for c in calls if c["name"] == "Client"] == []


def test_bigquery_oauth_driver_call(calls):
    run_connect(make_target("bigquery", {"project": "P"}))
    call = only_call(calls, "Client")
    assert call["args"] == ()
    assert call["kwargs"] == {"project": "P", "location": None}