# hotdocs-criterion: sha256:3e685236dbdef69d646878ba25450670075289b5325fe30f51f4c0b11294e1bc
"""AC-CONN-006: every execute/query logs a debug sql.run event, and a
debug sql.error event on failure, through dmt-logging; a failure is never
logged above debug.

dmt-logging is faked under a fresh temporary repo_root (flat-module shape)
and the connection is opened with that repo_root. The fake honours its
configured level and writes json LogRecord lines to a buffer file the test
controls."""

import dataclasses
import json

import pytest

import connectors

pytest.importorskip("duckdb")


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


def _duckdb_target():
    return TargetConfig(
        profile_name="test_profile",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )


def _fake_logging_source(buffer_path, level):
    return (
        "import datetime\n"
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "\n"
        "_ORDER = {'debug': 10, 'info': 20, 'warn': 30, 'warning': 30, 'error': 40}\n"
        "_BUFFER_PATH = " + repr(str(buffer_path)) + "\n"
        "_INITIAL_LEVEL = " + repr(level) + "\n"
        "_state = {'fmt': 'json', 'level': _INITIAL_LEVEL, 'stream': None,\n"
        "          'log_path': None, 'secrets': [], 'invocation_id': uuid.uuid4().hex}\n"
        "\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _state['fmt'] = fmt or 'json'\n"
        "    _state['level'] = level\n"
        "    _state['stream'] = stream\n"
        "    _state['log_path'] = log_path\n"
        "\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _state['secrets'].append(str(value))\n"
        "\n"
        "\n"
        "def redact(text):\n"
        "    text = str(text)\n"
        "    for secret in _state['secrets']:\n"
        "        text = text.replace(secret, '****')\n"
        "    return text\n"
        "\n"
        "\n"
        "def invocation_id():\n"
        "    return _state['invocation_id']\n"
        "\n"
        "\n"
        "def reset():\n"
        "    _state['fmt'] = 'json'\n"
        "    _state['level'] = _INITIAL_LEVEL\n"
        "    _state['stream'] = None\n"
        "    _state['log_path'] = None\n"
        "    _state['secrets'] = []\n"
        "    _state['invocation_id'] = uuid.uuid4().hex\n"
        "\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    if _ORDER.get(level, 0) < _ORDER.get(_state['level'], 20):\n"
        "        return\n"
        "    now = datetime.datetime.now(datetime.timezone.utc)\n"
        "    ts = now.strftime('%Y-%m-%dT%H:%M:%S.') + ('%03d' % (now.microsecond // 1000)) + 'Z'\n"
        "    record = {'ts': ts, 'level': level, 'event': event,\n"
        "              'msg': redact(msg), 'invocation_id': _state['invocation_id']}\n"
        "    for key, value in fields.items():\n"
        "        record[key] = value\n"
        "    with open(_BUFFER_PATH, 'a', encoding='utf-8') as handle:\n"
        "        handle.write(json.dumps(record, default=str) + '\\n')\n"
    )


def _make_repo_root(tmp_path, name, level):
    repo_root = tmp_path / name
    slug_dir = repo_root / "gen" / "dmt-logging"
    slug_dir.mkdir(parents=True)
    buffer_path = tmp_path / (name + "-buffer.jsonl")
    buffer_path.write_text("", encoding="utf-8")
    (slug_dir / "dmt_logging.py").write_text(
        _fake_logging_source(buffer_path, level), encoding="utf-8"
    )
    return repo_root, buffer_path


def _records(buffer_path):
    text = buffer_path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_sql_run_and_sql_error_logged_at_debug(tmp_path):
    repo_root, buffer_path = _make_repo_root(tmp_path, "debug_root", "debug")

    conn = connectors.connect(_duckdb_target(), repo_root=str(repo_root))
    try:
        conn.query("SELECT 42")
        with pytest.raises(connectors.QueryError):
            conn.execute("BROKEN")
    finally:
        conn.close()

    records = _records(buffer_path)

    runs = [
        r
        for r in records
        if r.get("event") == "sql.run" and r.get("sql") == "SELECT 42"
    ]
    assert runs, "no sql.run event for SELECT 42 in " + repr(records)
    run = runs[0]
    assert run["level"] == "debug"
    assert run["adapter"] == "duckdb"
    assert "duration_ms" in run
    assert isinstance(run["duration_ms"], int)
    assert not isinstance(run["duration_ms"], bool)
    assert run["duration_ms"] >= 0

    errors = [r for r in records if r.get("event") == "sql.error"]
    assert errors, "no sql.error event in " + repr(records)
    broken = [r for r in errors if r.get("sql") == "BROKEN"]
    assert broken, "no sql.error event with sql BROKEN in " + repr(errors)
    for r in broken:
        assert r["level"] == "debug"

    # A failure is never logged above debug.
    for r in records:
        if r.get("event") in ("sql.run", "sql.error"):
            assert r["level"] == "debug"


def test_failure_not_logged_at_info(tmp_path):
    repo_root, buffer_path = _make_repo_root(tmp_path, "info_root", "info")

    conn = connectors.connect(_duckdb_target(), repo_root=str(repo_root))
    try:
        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("BROKEN")
        assert field(excinfo.value, "sql") == "BROKEN"
    finally:
        conn.close()

    assert buffer_path.read_text(encoding="utf-8") == ""