# hotdocs-criterion: sha256:47f66f22dcec85c7bc090ddb87fdd4e46cadc8b93060f888605f6da4a9335abb
import importlib.util
import io
import json
import sys
from pathlib import Path

import project_config


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fake_logging_source(secrets_path, calls_path):
    # File-backed secret set so every loaded instance of this fake shares it.
    return (
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "from datetime import datetime, timezone\n"
        "\n"
        "_SECRETS_PATH = " + repr(str(secrets_path)) + "\n"
        "_CALLS_PATH = " + repr(str(calls_path)) + "\n"
        "_LEVELS = ['debug', 'info', 'warn', 'error']\n"
        "_state = {'fmt': 'text', 'level': 'info', 'stream': None, 'log_path': None,\n"
        "          'invocation_id': uuid.uuid4().hex}\n"
        "\n"
        "def _record(line):\n"
        "    with open(_CALLS_PATH, 'a', encoding='utf-8') as f:\n"
        "        f.write(line + '\\n')\n"
        "\n"
        "def _secrets():\n"
        "    try:\n"
        "        with open(_SECRETS_PATH, 'r', encoding='utf-8') as f:\n"
        "            return [json.loads(l) for l in f if l.strip()]\n"
        "    except FileNotFoundError:\n"
        "        return []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _state['fmt'] = fmt if fmt is not None else 'text'\n"
        "    _state['level'] = level\n"
        "    _state['stream'] = stream\n"
        "    _state['log_path'] = log_path\n"
        "    _record('configure')\n"
        "\n"
        "def register_secret(value):\n"
        "    _record('register_secret ' + json.dumps(value))\n"
        "    if not isinstance(value, str) or value == '':\n"
        "        return None\n"
        "    with open(_SECRETS_PATH, 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps(value) + '\\n')\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    out = text\n"
        "    for s in sorted(_secrets(), key=len, reverse=True):\n"
        "        out = out.replace(s, '***')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return _state['invocation_id']\n"
        "\n"
        "def reset():\n"
        "    _state['fmt'] = 'text'\n"
        "    _state['level'] = 'info'\n"
        "    _state['stream'] = None\n"
        "    _state['log_path'] = None\n"
        "    _state['invocation_id'] = uuid.uuid4().hex\n"
        "    open(_SECRETS_PATH, 'w', encoding='utf-8').close()\n"
        "    _record('reset')\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    _record('log')\n"
        "    if _LEVELS.index(level) < _LEVELS.index(_state['level']):\n"
        "        return None\n"
        "    now = datetime.now(timezone.utc)\n"
        "    ts = now.strftime('%Y-%m-%dT%H:%M:%S.') + '%03d' % (now.microsecond // 1000) + 'Z'\n"
        "    if _state['fmt'] == 'json':\n"
        "        rec = {'ts': ts, 'level': level, 'event': event, 'msg': msg,\n"
        "               'invocation_id': _state['invocation_id']}\n"
        "        for k, v in fields.items():\n"
        "            rec[k] = v\n"
        "        line = json.dumps(rec)\n"
        "    else:\n"
        "        line = ts + ' ' + level + ' ' + event + ' ' + msg\n"
        "    line = redact(line)\n"
        "    stream = _state['stream'] if _state['stream'] is not None else sys.stderr\n"
        "    stream.write(line + '\\n')\n"
        "    if _state['log_path']:\n"
        "        with open(_state['log_path'], 'a', encoding='utf-8') as f:\n"
        "            f.write(line + '\\n')\n"
        "    return None\n"
    )


def test_ac_cfg_006_load_target_registers_credential_secrets(tmp_path):
    repo_root = tmp_path / "repo"
    fake_dir = repo_root / "gen" / "dmt-logging"
    fake_dir.mkdir(parents=True)
    secrets_path = tmp_path / "secrets.jsonl"
    calls_path = tmp_path / "calls.log"
    fake_path = fake_dir / "dmt_logging.py"
    fake_path.write_text(_fake_logging_source(secrets_path, calls_path), encoding="utf-8")

    # Given: dmt-logging configured in json format to a buffer
    dmt_logging = load_module(str(fake_path), "dmt_logging")
    dmt_logging.reset()
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    # a minimal project "shop"
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    # and a profiles.yml in its directory
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: prod\n"
        "  outputs:\n"
        "    prod:\n"
        "      type: postgres\n"
        "      schema: core\n"
        "      password: \"pw-Secret-77\"\n"
        "      token: \"tok-Secret-88\"\n",
        encoding="utf-8",
    )

    project = project_config.load_project(str(project_dir))

    # When: load_target selects prod
    tgt = project_config.load_target(
        project,
        profiles_dir=str(project_dir),
        target="prod",
        repo_root=str(repo_root),
    )
    assert field(tgt, "target_name") == "prod"
    assert field(tgt, "type") == "postgres"
    assert field(tgt, "schema") == "core"

    # The fake dependency ran and received both secrets
    calls = calls_path.read_text(encoding="utf-8").splitlines() if calls_path.exists() else []
    registered = [
        json.loads(line[len("register_secret "):])
        for line in calls
        if line.startswith("register_secret ")
    ]
    assert "pw-Secret-77" in registered
    assert "tok-Secret-88" in registered

    # ... and then log is called
    dmt_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")

    out = buf.getvalue()
    lines = [l for l in out.splitlines() if l.strip()]
    assert len(lines) >= 1
    logged = lines[-1]
    record = json.loads(logged)
    assert record["event"] == "e"

    # Then: the logged line contains neither secret
    assert "pw-Secret-77" not in logged
    assert "tok-Secret-88" not in logged