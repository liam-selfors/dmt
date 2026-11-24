# hotdocs-criterion: sha256:78bce80a6717ba189dc3dd0825242797aa8cf1cef080379b6a2ef288d98aca44
import importlib.util
import os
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


def _gen_dir():
    return next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared_module(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_target():
    credentials = {
        "host": "localhost",
        "port": 5432,
        "user": "dmt_user",
        "password": SECRET,
        "dbname": "shop",
        "connect_retries": 2,
    }
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials=credentials,
    )
    try:
        project_config = _shared_module("project-config")
        return project_config.TargetConfig(**kwargs)
    except Exception:
        return types.SimpleNamespace(**kwargs)


class _FakeRaw:
    def __init__(self):
        self.autocommit = False
        self.closed = False

    def cursor(self):
        raw = self

        class _Cur:
            description = None

            def execute(self, sql, params=None):
                return None

            def fetchall(self):
                return []

            def close(self):
                return None

        return _Cur()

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

    mod.Error = Error
    mod.OperationalError = OperationalError
    state = {"calls": 0}

    def connect(*args, **kwargs):
        state["calls"] += 1
        if fail_times is None or state["calls"] <= fail_times:
            raise OperationalError(
                'connection failed: password authentication failed for password "' + SECRET + '"'
            )
        return _FakeRaw()

    mod.connect = connect
    mod._state = state
    return mod


def _patch_sleep(monkeypatch, waits):
    def fake_sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(time, "sleep", fake_sleep)
    ct = getattr(connectors, "time", None)
    if isinstance(ct, types.ModuleType) and ct is not time:
        monkeypatch.setattr(ct, "sleep", fake_sleep, raising=False)
    if callable(getattr(connectors, "sleep", None)):
        monkeypatch.setattr(connectors, "sleep", fake_sleep)


def test_ac_conn_002_retry_with_backoff_then_redacted_failure(monkeypatch):
    dmt_logging = _shared_module("dmt-logging")
    dmt_logging.reset()
    dmt_logging.register_secret(SECRET)
    try:
        target = _make_target()

        # First: fails twice, then succeeds.
        waits = []
        _patch_sleep(monkeypatch, waits)
        fake = _make_fake_psycopg(2)
        monkeypatch.setitem(sys.modules, "psycopg", fake)

        conn = connectors.connect(target)
        assert conn is not None
        assert fake._state["calls"] == 3
        assert waits == [1, 2]
        try:
            conn.close()
        except Exception:
            pass

        # Second: always fails.
        waits2 = []
        _patch_sleep(monkeypatch, waits2)
        fake2 = _make_fake_psycopg(None)
        monkeypatch.setitem(sys.modules, "psycopg", fake2)

        with pytest.raises(connectors.ConnectionFailed) as excinfo:
            connectors.connect(target)
        assert SECRET not in str(excinfo.value)
        for arg in excinfo.value.args:
            assert SECRET not in str(arg)
    finally:
        dmt_logging.reset()