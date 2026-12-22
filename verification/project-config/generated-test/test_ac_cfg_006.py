# hotdocs-criterion: sha256:342000ee2e1dd9536ed4d8a5c577de5cdf5f9c5cb4423f6c5300c2b72562ddeb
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
    return (
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "from datetime import datetime, timezone\n"
        "\n"
        "_SECRETS_PATH = " + repr(str(secrets_path)) + "\n"
        "_CALLS_PATH = " + repr(str(calls_path)) + "\n"
        "_state = {'fmt': 'text', 'level': 'info', 'stream': None, 'log_path': None,\n"
        "          'invocation_id': uuid.uuid4().hex}\n"
        "_LEVELS = ['debug', 'info', 'warn', 'error']\n"
        "\n"
        "def _record(name):\n"
        "    with open(_CALLS_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(name + '\\n')\n"
        "\n"
        "def _secrets():\n"
        "    try:\n"
        "        with open(_SECRETS_PATH, 'r', encoding='utf-8') as fh:\n"
        "            return [json.loads(line) for line in fh if line.strip()]\n"
        "    except FileNotFoundError:\n"
        "        return []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _record('configure')\n"
        "    _state['fmt'] = fmt or 'text'\n"
        "    _state['level'] = level\n"
        "    _state['stream'] = stream\n"
        "    _state['log_path'] = log_path\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    _record('register_secret')\n"
        "    if value:\n"
        "        with open(_SECRETS_PATH, 'a', encoding='utf-8') as fh:\n"
        "            fh.write(json.dumps(value) + '\\n')\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    out = text\n"
        "    for s in sorted(_secrets(), key=len, reverse=True):\n"
        "        if s:\n"
        "            out = out.replace(s, '***')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return _state['invocation_id']\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    _record('log')\n"
        "    if _LEVELS.index(level) < _LEVELS.index(_state['level']):\n"
        "        return None\n"
        "    stream = _state['stream'] if _state['stream'] is not None else sys.stderr\n"
        "    if _state['fmt'] == 'json':\n"
        "        ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + \\\n"
        "            '%03dZ' % (datetime.now(timezone.utc).microsecond // 1000)\n"
        "        rec = {'ts': ts, 'level': level, 'event': event, 'msg': msg,\n"
        "               'invocation_id': _state['invocation_id']}\n"
        "        for k, v in fields.items():\n"
        "            rec[k] = v\n"
        "        line = json.dumps(rec, default=str)\n"
        "    else:\n"
        "        line = level + ' ' + event + ' ' + msg\n"
        "    stream.write(redact(line) + '\\n')\n"
        "    return None\n"
        "\n"
        "def reset():\n"
        "    _state['fmt'] = 'text'\n"
        "    _state['level'] = 'info'\n"
        "    _state['stream'] = None\n"
        "    _state['log_path'] = None\n"
        "    _state['invocation_id'] = uuid.uuid4().hex\n"
        "    try:\n"
        "        open(_SECRETS_PATH, 'w', encoding='utf-8').close()\n"
        "    except OSError:\n"
        "        pass\n"
        "    return None\n"
    )


def test_ac_cfg_006_load_target_registers_secrets(tmp_path):
    repo_root = tmp_path / "repo"
    fake_dir = repo_root / "gen" / "dmt-logging"
    fake_dir.mkdir(parents=True)
    secrets_path = tmp_path / "secrets.jsonl"
    calls_path = tmp_path / "calls.log"
    fake_path = fake_dir / "dmt_logging.py"
    fake_path.write_text(
        _fake_logging_source(secrets_path, calls_path), encoding="utf-8"
    )

    dmt_logging = load_module(str(fake_path.resolve()), "dmt_logging")
    dmt_logging.reset()
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    profiles = (
        "shop:\n"
        + "  target: prod\n"
        + "  outputs:\n"
        + "    prod:\n"
        + "      type: postgres\n"
        + "      schema: core\n"
        + "      host: localhost\n"
        + "      user: u\n"
        + "      dbname: shopdb\n"
        + "      password: " + json.dumps("pw-Secret-77") + "\n"
        + "      token: " + json.dumps("tok-Secret-88") + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

    try:
        project = project_config.load_project(str(project_dir))
        target = project_config.load_target(
            project,
            profiles_dir=str(project_dir),
            target="prod",
            repo_root=str(repo_root),
        )
        assert field(target, "target_name") == "prod"

        dmt_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")

        calls = calls_path.read_text(encoding="utf-8").splitlines()
        assert "register_secret" in calls, "load_target never called register_secret"

        output = buf.getvalue()
        lines = [ln for ln in output.splitlines() if ln.strip()]
        assert lines, "expected a logged line in the buffer"
        logged = [ln for ln in lines if json.loads(ln).get("event") == "e"]
        assert logged, "expected the line for event 'e' to be logged"
        line = logged[-1]
        assert "pw-Secret-77" not in line
        assert "tok-Secret-88" not in line
    finally:
        dmt_logging.reset()
        if sys.modules.get("dmt_logging") is dmt_logging:
            del sys.modules["dmt_logging"]