# hotdocs-criterion: sha256:8f9323b8fd3346b40ed9b932f3b509467cbdf49dba05e0b7508457f7517ba5cb
import sys
import time
import types
import dataclasses
from pathlib import Path

import pytest

import connectors


SECRET = "pw-Secret-55"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _write_fake_logging(repo_root, log_file):
    base = Path(repo_root) / "gen" / "dmt-logging"
    base.mkdir(parents=True, exist_ok=True)
    src = (
        "import sys\n"
        "_LOG_FILE = " + repr(str(log_file)) + "\n"
        "_SECRETS = set([" + repr(SECRET) + "])\n"
        "\n"
        "def _note(line):\n"
        "    with open(_LOG_FILE, 'a') as fh:\n"
        "        fh.write(line + '\\n')\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _SECRETS.add(str(value))\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    _note('redact')\n"
        "    out = str(text)\n"
        "    for s in sorted(_SECRETS, key=len, reverse=True):\n"
        "        if s:\n"
        "            out = out.replace(s, '***')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return '00000000-0000-0000-0000-000000000000'\n"
        "\n"
        "def reset():\n"
        "    _SECRETS.clear()\n"
        "    _SECRETS.add(" + repr(SECRET) + ")\n"
        "    return None\n"
    )
    (base / "dmt_logging.py").write_text(src)


class _FakeCursor:
    description = None
    rowcount = 0

    def execute(self, *args, **kwargs):
        return self

    def fetchall(self):
        return []

    def fetchone(self):
        return None

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeConn:
    autocommit = True
    closed = False

    def cursor(self, *args, **kwargs):
        return _FakeCursor()

    def execute(self, *args, **kwargs):
        return _FakeCursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _make_psycopg(fail_times):
    mod = types.ModuleType("psycopg")

    class Error(Exception):
        pass

    class OperationalError(Error):
        pass

    class DatabaseError(Error):
        pass

    mod.Error = Error
    mod.OperationalError = OperationalError
    mod.DatabaseError = DatabaseError
    errors_mod = types.ModuleType("psycopg.errors")
    errors_mod.Error = Error
    errors_mod.OperationalError = OperationalError
    errors_mod.DatabaseError = DatabaseError
    mod.errors = errors_mod
    rows_mod = types.ModuleType("psycopg.rows")
    rows_mod.dict_row = object()
    mod.rows = rows_mod

    state = {"calls": 0}

    def connect(*args, **kwargs):
        state["calls"] += 1
        if fail_times is None or state["calls"] <= fail_times:
            raise OperationalError(
                "connection failed: password authentication failed, password=" + SECRET
            )
        return _FakeConn()

    mod.connect = connect
    mod._state = state
    return mod, errors_mod, rows_mod


def _install_psycopg(monkeypatch, fail_times):
    mod, errors_mod, rows_mod = _make_psycopg(fail_times)
    monkeypatch.setitem(sys.modules, "psycopg", mod)
    monkeypatch.setitem(sys.modules, "psycopg.errors", errors_mod)
    monkeypatch.setitem(sys.modules, "psycopg.rows", rows_mod)
    return mod


def _target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={
            "host": "localhost",
            "port": 5432,
            "user": "dmt",
            "password": SECRET,
            "dbname": "shop",
            "connect_retries": 2,
        },
    )


def _patch_sleep(monkeypatch, waits):
    def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(time, "sleep", fake_sleep)
    if hasattr(connectors, "time"):
        monkeypatch.setattr(connectors.time, "sleep", fake_sleep)
    if hasattr(connectors, "sleep"):
        monkeypatch.setattr(connectors, "sleep", fake_sleep)


def test_ac_conn_002_retry_backoff_and_redacted_failure(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_file = tmp_path / "logging_calls.log"
    _write_fake_logging(repo_root, log_file)

    # First: fails twice, then succeeds.
    waits = []
    _patch_sleep(monkeypatch, waits)
    fake = _install_psycopg(monkeypatch, fail_times=2)

    conn = connectors.connect(_target(), repo_root=str(repo_root))
    assert conn is not None
    assert fake._state["calls"] == 3
    assert [float(w) for w in waits] == [1.0, 2.0]
    try:
        conn.close()
    except Exception:
        pass

    # Second: always fails.
    waits2 = []
    _patch_sleep(monkeypatch, waits2)
    _install_psycopg(monkeypatch, fail_times=None)

    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(_target(), repo_root=str(repo_root))

    message = str(excinfo.value)
    assert SECRET not in message
    for arg in excinfo.value.args:
        assert SECRET not in str(arg)