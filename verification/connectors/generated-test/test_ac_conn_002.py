# hotdocs-criterion: sha256:2a796d5aa6a88202f9faa26e9bb973bdd383f32342a456542fb700ac65f94e37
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


def _gen_dir():
    return next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _shared_dependency(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_target():
    credentials = {
        "host": "db.example.invalid",
        "port": 5432,
        "user": "dmt_user",
        "password": SECRET,
        "dbname": "warehouse",
        "connect_retries": 2,
    }
    target_cls = None
    try:
        project_config = _shared_dependency("project-config")
        target_cls = getattr(project_config, "TargetConfig", None)
    except Exception:
        target_cls = None
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="warehouse",
        threads=4,
        credentials=credentials,
    )
    if target_cls is not None:
        return target_cls(**kwargs)
    return types.SimpleNamespace(**kwargs)


class _FakeCursor:
    def __init__(self):
        self.description = None

    def execute(self, sql, params=None):
        return None

    def fetchall(self):
        return []

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class _FakeRaw:
    def __init__(self):
        self.autocommit = True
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


def _fake_psycopg(fail_times):
    module = types.ModuleType("psycopg")

    class Error(Exception):
        pass

    class OperationalError(Error):
        pass

    module.Error = Error
    module.OperationalError = OperationalError
    module.calls = []

    def connect(*args, **kwargs):
        module.calls.append((args, kwargs))
        if fail_times is None or len(module.calls) <= fail_times:
            raise OperationalError(
                'connection failed: password authentication failed (password "' + SECRET + '")'
            )
        return _FakeRaw()

    module.connect = connect
    return module


def test_connect_retries_with_backoff_and_redacts_failure(monkeypatch):
    dmt_logging = _shared_dependency("dmt-logging")
    dmt_logging.reset()
    try:
        dmt_logging.register_secret(SECRET)

        waits = []

        def fake_sleep(seconds):
            waits.append(seconds)

        monkeypatch.setattr(time, "sleep", fake_sleep)
        if hasattr(connectors, "sleep"):
            monkeypatch.setattr(connectors, "sleep", fake_sleep)

        target = _make_target()

        # First: fails twice, then succeeds.
        flaky = _fake_psycopg(2)
        monkeypatch.setitem(sys.modules, "psycopg", flaky)
        conn = connectors.connect(target)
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
        broken = _fake_psycopg(None)
        monkeypatch.setitem(sys.modules, "psycopg", broken)
        with pytest.raises(connectors.ConnectionFailed) as excinfo:
            connectors.connect(target)
        assert len(broken.calls) == 3
        assert [float(w) for w in waits] == [1.0, 2.0]
        message = str(excinfo.value)
        assert SECRET not in message
        for arg in excinfo.value.args:
            assert SECRET not in str(arg)
    finally:
        dmt_logging.reset()