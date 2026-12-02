# hotdocs-criterion: sha256:bda856e6c395338f88e9f3f5969d1b07bf8013644f18739f305fc5b4e5689622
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


def _tool_gen_dir():
    return next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")


def _load_project_config():
    base = _tool_gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _write_fake_dmt_logging(repo_root, secrets_path):
    target_dir = Path(repo_root) / "gen" / "dmt-logging"
    target_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "import datetime",
        "import json",
        "import os",
        "import sys",
        "import uuid",
        "",
        "_SECRETS_PATH = " + repr(str(secrets_path)),
        "_LEVELS = ['debug', 'info', 'warn', 'error']",
        "_state = {'fmt': 'text', 'level': 'info', 'stream': None, 'log_path': None, 'id': uuid.uuid4().hex}",
        "",
        "def _secrets():",
        "    if not os.path.exists(_SECRETS_PATH):",
        "        return []",
        "    with open(_SECRETS_PATH, 'r', encoding='utf-8') as fh:",
        "        return [line.rstrip('\\n') for line in fh if line.rstrip('\\n')]",
        "",
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):",
        "    _state['fmt'] = fmt or 'text'",
        "    _state['level'] = level",
        "    _state['stream'] = stream",
        "    _state['log_path'] = log_path",
        "",
        "def log(level, event, msg, **fields):",
        "    lv = 'warn' if level == 'warning' else level",
        "    if lv in _LEVELS and _state['level'] in _LEVELS and _LEVELS.index(lv) < _LEVELS.index(_state['level']):",
        "        return",
        "    ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + '000Z'",
        "    record = {'ts': ts, 'level': level, 'event': event, 'msg': redact(str(msg)), 'invocation_id': _state['id']}",
        "    for k, v in fields.items():",
        "        record[k] = v",
        "    line = redact(json.dumps(record, default=str))",
        "    stream = _state['stream'] if _state['stream'] is not None else sys.stderr",
        "    stream.write(line + '\\n')",
        "",
        "def register_secret(value):",
        "    if not value:",
        "        return",
        "    with open(_SECRETS_PATH, 'a', encoding='utf-8') as fh:",
        "        fh.write(str(value) + '\\n')",
        "",
        "def redact(text):",
        "    out = str(text)",
        "    for s in sorted(_secrets(), key=len, reverse=True):",
        "        out = out.replace(s, '***')",
        "    return out",
        "",
        "def invocation_id():",
        "    return _state['id']",
        "",
        "def reset():",
        "    if os.path.exists(_SECRETS_PATH):",
        "        os.remove(_SECRETS_PATH)",
        "    _state['fmt'] = 'text'",
        "    _state['level'] = 'info'",
        "    _state['stream'] = None",
        "    _state['log_path'] = None",
        "    _state['id'] = uuid.uuid4().hex",
        "",
    ]
    path = target_dir / "dmt_logging.py"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


class _FakeCursor:
    def __init__(self):
        self.description = None

    def execute(self, sql, params=None):
        return None

    def fetchall(self):
        return []

    def close(self):
        return None


class _FakeRaw:
    def __init__(self):
        self.autocommit = False
        self.closed = False

    def cursor(self):
        return _FakeCursor()

    def execute(self, sql, params=None):
        return _FakeCursor()

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        self.closed = True


def _make_fake_psycopg(fail_times):
    mod = types.ModuleType("psycopg")

    class Error(Exception):
        pass

    class OperationalError(Error):
        pass

    calls = []

    def connect(*args, **kwargs):
        calls.append((args, kwargs))
        if fail_times is None or len(calls) <= fail_times:
            raise OperationalError(
                'connection to server failed: FATAL: password authentication failed (password "'
                + SECRET
                + '")'
            )
        return _FakeRaw()

    mod.Error = Error
    mod.OperationalError = OperationalError
    mod.connect = connect
    mod.calls = calls
    return mod


def test_ac_conn_002_retry_with_backoff_then_redacted_failure(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    secrets_path = tmp_path / "secrets.txt"
    fake_logging_path = _write_fake_dmt_logging(repo_root, secrets_path)

    # Register the password as a secret through the dmt-logging interface.
    dmt_logging = load_module(str(fake_logging_path), "dmt_logging")
    dmt_logging.reset()
    dmt_logging.register_secret(SECRET)
    assert SECRET not in dmt_logging.redact("x " + SECRET + " y")

    project_config = _load_project_config()
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="app",
        threads=4,
        credentials={
            "host": "db.example.invalid",
            "user": "app_user",
            "password": SECRET,
            "dbname": "app",
            "connect_retries": 2,
        },
    )

    waits = []

    def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(time, "sleep", fake_sleep)
    if hasattr(connectors, "sleep"):
        monkeypatch.setattr(connectors, "sleep", fake_sleep)

    # First: fails twice, then succeeds.
    flaky = _make_fake_psycopg(fail_times=2)
    monkeypatch.setitem(sys.modules, "psycopg", flaky)

    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        assert conn is not None
        assert len(flaky.calls) == 3
        assert [float(w) for w in waits] == [1.0, 2.0]
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # Second: always fails.
    waits.clear()
    broken = _make_fake_psycopg(fail_times=None)
    monkeypatch.setitem(sys.modules, "psycopg", broken)

    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target, repo_root=str(repo_root))

    assert len(broken.calls) == 3
    assert [float(w) for w in waits] == [1.0, 2.0]
    message = str(excinfo.value)
    assert SECRET not in message
    for arg in excinfo.value.args:
        assert SECRET not in str(arg)