# hotdocs-criterion: sha256:9c7b5606d3708ca8a325319f3ae3fd212b383f015034d0a92c7ac3600eb8616f
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import connectors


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


def _make_target():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    project_config = load_module(str(path), "project_config")
    return project_config.TargetConfig(
        profile_name="t",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )


def _write_fake_logging(repo_root, log_file):
    slug_dir = repo_root / "gen" / "dmt-logging"
    slug_dir.mkdir(parents=True)
    src = (
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "import datetime\n"
        "\n"
        "_LOG_FILE = " + repr(str(log_file)) + "\n"
        "_state = " + repr({"fmt": "text", "level": "info", "stream": None, "log_path": None}) + "\n"
        "_secrets = set()\n"
        "_inv = [uuid.uuid4().hex]\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _state['fmt'] = fmt if fmt is not None else 'text'\n"
        "    _state['level'] = level\n"
        "    _state['stream'] = stream\n"
        "    _state['log_path'] = log_path\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'\n"
        "    record = {'ts': ts, 'level': level, 'event': event, 'msg': msg, 'invocation_id': _inv[0]}\n"
        "    for k, v in fields.items():\n"
        "        record[k] = v\n"
        "    with open(_LOG_FILE, 'a') as fh:\n"
        "        fh.write(json.dumps(record, default=repr) + '\\n')\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _secrets.add(value)\n"
        "\n"
        "def redact(text):\n"
        "    for s in _secrets:\n"
        "        text = text.replace(s, '****')\n"
        "    return text\n"
        "\n"
        "def invocation_id():\n"
        "    return _inv[0]\n"
        "\n"
        "def reset():\n"
        "    _state['fmt'] = 'text'\n"
        "    _state['level'] = 'info'\n"
        "    _state['stream'] = None\n"
        "    _state['log_path'] = None\n"
        "    _secrets.clear()\n"
        "    _inv[0] = uuid.uuid4().hex\n"
    )
    (slug_dir / "dmt_logging.py").write_text(src)


def test_ac_conn_006_sql_run_and_sql_error_logged(tmp_path):
    pytest.importorskip("duckdb")

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_file = tmp_path / "log_calls.jsonl"
    _write_fake_logging(repo_root, log_file)

    target = _make_target()
    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        rows = conn.query("SELECT 42")
        assert len(rows) == 1
        raised = False
        try:
            conn.execute("BROKEN")
        except Exception:
            raised = True
        assert raised, "execute('BROKEN') should fail"
    finally:
        conn.close()

    assert log_file.is_file(), "dmt-logging was never called"
    records = [json.loads(line) for line in log_file.read_text().splitlines() if line.strip()]

    runs = [
        r for r in records
        if r.get("event") == "sql.run"
        and r.get("level") == "debug"
        and r.get("adapter") == "duckdb"
        and r.get("sql") == "SELECT 42"
    ]
    assert runs, "no debug sql.run event for SELECT 42: " + repr(records)
    run = runs[0]
    assert "duration_ms" in run
    assert isinstance(run["duration_ms"], int) and not isinstance(run["duration_ms"], bool)
    assert run["duration_ms"] >= 0

    errors = [r for r in records if r.get("event") == "sql.error" and r.get("level") == "warn"]
    assert errors, "no warn sql.error event: " + repr(records)