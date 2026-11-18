# hotdocs-criterion: sha256:52c0c2b57b38cd455d7dc8101bca5901bac3aec8d27df8603a256c2b716c6d1a
import dataclasses
import json
from pathlib import Path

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


def _write_fake_logging(repo_root, log_file):
    slug_dir = Path(repo_root) / "gen" / "dmt-logging"
    slug_dir.mkdir(parents=True, exist_ok=True)
    src = (
        "import json\n"
        "import sys\n"
        "from datetime import datetime, timezone\n"
        "\n"
        "_LOG_FILE = " + repr(str(log_file)) + "\n"
        "_STATE = {'fmt': None, 'level': 'info', 'stream': None, 'log_path': None}\n"
        "_SECRETS = set()\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _STATE['fmt'] = fmt\n"
        "    _STATE['level'] = level\n"
        "    _STATE['stream'] = stream\n"
        "    _STATE['log_path'] = log_path\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    if value:\n"
        "        _SECRETS.add(str(value))\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    out = str(text)\n"
        "    for s in _SECRETS:\n"
        "        out = out.replace(s, '****')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return 'fake-invocation'\n"
        "\n"
        "def reset():\n"
        "    _STATE['fmt'] = None\n"
        "    _STATE['level'] = 'info'\n"
        "    _STATE['stream'] = None\n"
        "    _STATE['log_path'] = None\n"
        "    _SECRETS.clear()\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + "
        "'%03dZ' % (datetime.now(timezone.utc).microsecond // 1000)\n"
        "    rec = {'ts': ts, 'level': level, 'event': event, 'msg': msg,\n"
        "           'invocation_id': invocation_id()}\n"
        "    for k, v in fields.items():\n"
        "        rec[k] = v\n"
        "    with open(_LOG_FILE, 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps(rec, default=str) + '\\n')\n"
        "    return None\n"
    )
    (slug_dir / "dmt_logging.py").write_text(src, encoding="utf-8")


def _read_records(log_file):
    if not Path(log_file).is_file():
        return []
    records = []
    for line in Path(log_file).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


def test_ac_conn_006_sql_run_and_sql_error_events(tmp_path):
    pytest.importorskip("duckdb")

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_file = tmp_path / "log_buffer.jsonl"
    _write_fake_logging(repo_root, log_file)

    target = TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )

    conn = connectors.connect(target, repo_root=str(repo_root))
    try:
        rows = conn.query("SELECT 42")
        assert isinstance(rows, list)
        with pytest.raises(connectors.QueryError):
            conn.execute("BROKEN")
    finally:
        conn.close()

    records = _read_records(log_file)

    run_events = [
        r for r in records
        if r.get("event") == "sql.run"
        and r.get("adapter") == "duckdb"
        and r.get("sql") == "SELECT 42"
    ]
    assert run_events, "no sql.run event for SELECT 42 in: " + repr(records)
    run = run_events[0]
    assert run.get("level") == "debug"
    assert "duration_ms" in run
    assert isinstance(run["duration_ms"], int)
    assert not isinstance(run["duration_ms"], bool)
    assert run["duration_ms"] >= 0

    error_events = [r for r in records if r.get("event") == "sql.error"]
    assert error_events, "no sql.error event in: " + repr(records)
    assert any(r.get("level") == "warn" for r in error_events)