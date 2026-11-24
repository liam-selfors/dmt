# hotdocs-criterion: sha256:95f1cab0a183f02f64d0062d780a961705471c9c6fa9b75e0392ee64415f9c8b
import importlib.util
import sys
import time
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


SECRET = "pw-Secret-55"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def write_fake_logging(repo_root, secrets_path, calls_path):
    d = repo_root / "gen" / "dmt-logging"
    d.mkdir(parents=True, exist_ok=True)
    src = (
        "import sys\n"
        "import uuid\n"
        "\n"
        "SECRETS_PATH = " + repr(str(secrets_path)) + "\n"
        "CALLS_PATH = " + repr(str(calls_path)) + "\n"
        "_INVOCATION = [uuid.uuid4().hex]\n"
        "\n"
        "def _note(line):\n"
        "    with open(CALLS_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(line + '\\n')\n"
        "\n"
        "def _secrets():\n"
        "    try:\n"
        "        with open(SECRETS_PATH, 'r', encoding='utf-8') as fh:\n"
        "            return [s for s in fh.read().split('\\n') if s]\n"
        "    except FileNotFoundError:\n"
        "        return []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _note('configure')\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    _note('log')\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    _note('register_secret')\n"
        "    if value:\n"
        "        with open(SECRETS_PATH, 'a', encoding='utf-8') as fh:\n"
        "            fh.write(str(value) + '\\n')\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    _note('redact')\n"
        "    out = str(text)\n"
        "    for s in sorted(_secrets(), key=len, reverse=True):\n"
        "        out = out.replace(s, '****')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return _INVOCATION[0]\n"
        "\n"
        "def reset():\n"
        "    _INVOCATION[0] = uuid.uuid4().hex\n"
        "    try:\n"
        "        open(SECRETS_PATH, 'w', encoding='utf-8').close()\n"
        "    except OSError:\n"
        "        pass\n"
        "    return None\n"
    )
    path = d / "dmt_logging.py"
    path.write_text(src, encoding="utf-8")
    return path


def make_fake_psycopg(fail_times):
    mod = types.ModuleType("psycopg")

    class Error(Exception):
        pass

    class OperationalError(Error):
        pass

    class FakeRaw:
        def __init__(self):
            self.autocommit = False
            self.closed = False

        def cursor(self):
            raise AssertionError("not used in this test")

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            self.closed = True

    state = {"calls": 0}

    def connect(*args, **kwargs):
        state["calls"] += 1
        if fail_times is None or state["calls"] <= fail_times:
            raise OperationalError(
                "connection failed: password authentication failed for password " + SECRET
            )
        return FakeRaw()

    mod.Error = Error
    mod.OperationalError = OperationalError
    mod.DatabaseError = Error
    mod.connect = connect
    mod._state = state
    return mod


def make_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shopdb",
        threads=4,
        credentials={
            "host": "localhost",
            "port": 5432,
            "user": "dmt_user",
            "password": SECRET,
            "dbname": "shopdb",
            "connect_retries": 2,
        },
    )


def test_ac_conn_002_retry_backoff_and_redacted_failure(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    secrets_path = tmp_path / "secrets.txt"
    calls_path = tmp_path / "logging_calls.txt"
    fake_path = write_fake_logging(repo_root, secrets_path, calls_path)

    fake_logging = load_module(str(fake_path), "dmt_logging")
    fake_logging.register_secret(SECRET)
    assert SECRET in secrets_path.read_text(encoding="utf-8")

    waits = []

    def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(time, "sleep", fake_sleep)

    # First: fails twice, then succeeds.
    flaky = make_fake_psycopg(2)
    monkeypatch.setitem(sys.modules, "psycopg", flaky)

    conn = connectors.connect(make_target(), repo_root=str(repo_root))
    assert conn is not None
    assert field(conn, "adapter_type") == "postgres"
    assert flaky._state["calls"] == 3
    assert [float(w) for w in waits] == [1.0, 2.0]
    try:
        conn.close()
    except Exception:
        pass

    # Second: always fails.
    waits.clear()
    failing = make_fake_psycopg(None)
    monkeypatch.setitem(sys.modules, "psycopg", failing)

    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(make_target(), repo_root=str(repo_root))

    exc = excinfo.value
    assert SECRET not in str(exc)
    for arg in getattr(exc, "args", ()):
        assert SECRET not in str(arg)
    message = getattr(exc, "message", None)
    if message is not None:
        assert SECRET not in str(message)
    assert failing._state["calls"] == 3