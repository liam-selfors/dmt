# hotdocs-criterion: sha256:163b771ebdd02ee26cc9b249fe52ad2280f817d88efcb37e20ca86dd7a82989f
"""AC-CONN-002: driver connect errors are retried with 1 s, 2 s, ... waits,
then raise ConnectionFailed with the driver's message redacted."""

import dataclasses
import importlib.util
import sys
import time
import types
from pathlib import Path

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


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def write_fake_logging(repo_root, secrets_path, log_path):
    slug_dir = Path(repo_root) / "gen" / "dmt-logging"
    slug_dir.mkdir(parents=True, exist_ok=True)
    src = (
        "import sys\n"
        "SECRETS_PATH = " + repr(str(secrets_path)) + "\n"
        "LOG_PATH = " + repr(str(log_path)) + "\n"
        "\n"
        "def _secrets():\n"
        "    try:\n"
        "        with open(SECRETS_PATH, 'r', encoding='utf-8') as fh:\n"
        "            return [line.rstrip('\\n') for line in fh if line.rstrip('\\n')]\n"
        "    except FileNotFoundError:\n"
        "        return []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(str(level) + ' ' + str(event) + ' ' + redact(str(msg)) + '\\n')\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    if not value:\n"
        "        return None\n"
        "    with open(SECRETS_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(str(value) + '\\n')\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    out = str(text)\n"
        "    for s in sorted(_secrets(), key=len, reverse=True):\n"
        "        out = out.replace(s, '***')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return '00000000-0000-0000-0000-000000000000'\n"
        "\n"
        "def reset():\n"
        "    with open(SECRETS_PATH, 'w', encoding='utf-8') as fh:\n"
        "        fh.write('')\n"
        "    return None\n"
    )
    path = slug_dir / "dmt_logging.py"
    path.write_text(src, encoding="utf-8")
    return path


class FakeCursor:
    def __init__(self):
        self.description = None

    def execute(self, sql, params=None):
        return None

    def fetchall(self):
        return []

    def close(self):
        return None


class FakeRaw:
    def __init__(self):
        self.autocommit = True
        self.closed = False

    def cursor(self):
        return FakeCursor()

    def execute(self, sql, params=None):
        return FakeCursor()

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        self.closed = True


def make_fake_psycopg(failures):
    """failures: number of failing attempts before success (None = always fail)."""
    mod = types.ModuleType("psycopg")

    class Error(Exception):
        pass

    class InterfaceError(Error):
        pass

    class DatabaseError(Error):
        pass

    class OperationalError(DatabaseError):
        pass

    mod.Error = Error
    mod.InterfaceError = InterfaceError
    mod.DatabaseError = DatabaseError
    mod.OperationalError = OperationalError
    mod.calls = []

    def connect(*args, **kwargs):
        mod.calls.append((args, kwargs))
        if failures is None or len(mod.calls) <= failures:
            raise OperationalError(
                "connection failed: password authentication failed for password "
                + SECRET
            )
        return FakeRaw()

    mod.connect = connect
    return mod


def make_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="db",
        threads=4,
        credentials={
            "host": "localhost",
            "port": 5432,
            "user": "u",
            "password": SECRET,
            "dbname": "db",
            "connect_retries": 2,
        },
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    secrets_path = tmp_path / "secrets.txt"
    log_path = tmp_path / "log.txt"
    fake_path = write_fake_logging(repo_root, secrets_path, log_path)

    saved = sys.modules.get("dmt_logging", None)
    had = "dmt_logging" in sys.modules
    fake_logging = load_module(str(fake_path), "dmt_logging")
    fake_logging.register_secret(SECRET)

    waits = []

    def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(time, "sleep", fake_sleep)
    if hasattr(connectors, "sleep"):
        monkeypatch.setattr(connectors, "sleep", fake_sleep)

    try:
        yield {"repo_root": str(repo_root), "waits": waits}
    finally:
        if had:
            sys.modules["dmt_logging"] = saved
        else:
            sys.modules.pop("dmt_logging", None)


def test_connect_retries_with_backoff_then_redacted_failure(env, monkeypatch):
    waits = env["waits"]
    repo_root = env["repo_root"]

    # First: fails twice, then succeeds.
    fake = make_fake_psycopg(2)
    monkeypatch.setitem(sys.modules, "psycopg", fake)

    conn = connectors.connect(make_target(), repo_root=repo_root)
    try:
        assert conn is not None
        assert field(conn, "adapter_type") == "postgres"
        assert len(fake.calls) == 3
        assert [float(w) for w in waits] == [1.0, 2.0]
    finally:
        conn.close()

    # Second: always fails.
    del waits[:]
    always = make_fake_psycopg(None)
    monkeypatch.setitem(sys.modules, "psycopg", always)

    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(make_target(), repo_root=repo_root)

    message = str(excinfo.value)
    assert SECRET not in message
    for arg in excinfo.value.args:
        assert SECRET not in str(arg)
    assert len(always.calls) == 3
    assert [float(w) for w in waits] == [1.0, 2.0]