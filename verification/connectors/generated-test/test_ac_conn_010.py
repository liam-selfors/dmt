# hotdocs-criterion: sha256:18b43a32bb1a5939b05d402e9ffffe1d1dcaa164999a8015ed99f8f928adcb8b
import dataclasses
import json
import sys
import time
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


def make_target(adapter_type, credentials, database=None):
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter_type,
        schema="main",
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def write_fake_logging(repo_root, log_file):
    d = repo_root / "gen" / "dmt-logging"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "import json\n"
        "_LOG = " + repr(str(log_file)) + "\n"
        "_secrets = []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    rec = {'level': level, 'event': event, 'msg': msg}\n"
        "    rec.update(fields)\n"
        "    with open(_LOG, 'a') as f:\n"
        "        f.write(json.dumps(rec, default=str) + '\\n')\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _secrets.append(value)\n"
        "\n"
        "def redact(text):\n"
        "    for s in _secrets:\n"
        "        text = text.replace(s, '***')\n"
        "    return text\n"
        "\n"
        "def invocation_id():\n"
        "    return '00000000-0000-0000-0000-000000000000'\n"
        "\n"
        "def reset():\n"
        "    del _secrets[:]\n"
    )
    (d / "dmt_logging.py").write_text(src)


@pytest.fixture
def repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    log_file = tmp_path / "log.jsonl"
    write_fake_logging(root, log_file)
    return root, log_file


class _Cursor:
    description = None

    def execute(self, sql, params=None):
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        pass


def test_postgres_transactions(monkeypatch, repo_root):
    root, _ = repo_root
    connect_calls = []
    events = []

    class FakePgConn:
        def __init__(self):
            object.__setattr__(self, "_autocommit", None)

        @property
        def autocommit(self):
            return self._autocommit

        @autocommit.setter
        def autocommit(self, value):
            events.append(("autocommit", value))
            object.__setattr__(self, "_autocommit", value)

        def commit(self):
            events.append(("commit",))

        def rollback(self):
            events.append(("rollback",))

        def cursor(self, *a, **k):
            return _Cursor()

        def close(self):
            pass

    def fake_connect(*args, **kwargs):
        connect_calls.append((args, kwargs))
        return FakePgConn()

    psycopg = types.ModuleType("psycopg")
    psycopg.connect = fake_connect
    monkeypatch.setitem(sys.modules, "psycopg", psycopg)

    conn = connectors.connect(
        make_target("postgres", {"dsn": "postgresql://x"}), repo_root=str(root)
    )
    conn.begin()
    conn.commit()
    conn.begin()
    conn.rollback()

    assert len(connect_calls) == 1
    args, kwargs = connect_calls[0]
    assert args == ("postgresql://x",)
    assert kwargs == {
        "application_name": "dmt",
        "connect_timeout": None,
        "autocommit": True,
    }

    autocommit_values = [e[1] for e in events if e[0] == "autocommit"]
    assert autocommit_values == [True, False, True, False, True]
    others = [e[0] for e in events if e[0] != "autocommit"]
    assert others == ["commit", "rollback"]


def test_snowflake_transactions(monkeypatch, repo_root):
    root, _ = repo_root
    calls = []

    class FakeSfConn:
        def autocommit(self, flag):
            calls.append(("autocommit", flag))

        def commit(self):
            calls.append(("commit",))

        def rollback(self):
            calls.append(("rollback",))

        def cursor(self, *a, **k):
            return _Cursor()

        def close(self):
            pass

    def fake_connect(*args, **kwargs):
        return FakeSfConn()

    snowflake = types.ModuleType("snowflake")
    snowflake.__path__ = []
    connector_mod = types.ModuleType("snowflake.connector")
    connector_mod.connect = fake_connect
    snowflake.connector = connector_mod
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector_mod)

    conn = connectors.connect(
        make_target("snowflake", {"account": "a", "user": "u", "password": "p"}),
        repo_root=str(root),
    )
    start = len(calls)
    conn.begin()
    conn.commit()

    after = calls[start:]
    autocommit_flags = [c[1] for c in after if c[0] == "autocommit"]
    assert autocommit_flags == [False, True]
    assert ("commit",) in after
    assert after.index(("autocommit", False)) < after.index(("autocommit", True))


def test_duckdb_sql_run_duration(monkeypatch, repo_root):
    root, log_file = repo_root

    class FakeDuck:
        def __init__(self):
            self.description = None
            self._rows = []

        def execute(self, sql, params=None):
            self.description = [("1", None, None, None, None, None, None)]
            self._rows = [(1,)]
            return self

        def fetchall(self):
            return list(self._rows)

        def fetchone(self):
            return self._rows[0] if self._rows else None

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

    def fake_connect(database=":memory:", read_only=False, **kwargs):
        return FakeDuck()

    duckdb = types.ModuleType("duckdb")
    duckdb.connect = fake_connect
    monkeypatch.setitem(sys.modules, "duckdb", duckdb)

    conn = connectors.connect(make_target("duckdb", {}), repo_root=str(root))

    if log_file.exists():
        log_file.write_text("")

    values = [10.0, 10.25]
    state = {"i": 0}

    def fake_monotonic():
        i = state["i"]
        state["i"] = i + 1
        return values[i] if i < len(values) else values[-1]

    monkeypatch.setattr(time, "monotonic", fake_monotonic)
    if hasattr(connectors, "monotonic"):
        monkeypatch.setattr(connectors, "monotonic", fake_monotonic)

    conn.query("SELECT 1")

    assert log_file.exists()
    records = [
        json.loads(line)
        for line in log_file.read_text().splitlines()
        if line.strip()
    ]
    runs = [r for r in records if r.get("event") == "sql.run"]
    assert runs, records
    assert runs[-1]["duration_ms"] == 250