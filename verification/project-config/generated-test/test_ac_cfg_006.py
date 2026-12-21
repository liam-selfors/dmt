# hotdocs-criterion: sha256:a23ba18588b7e0bf23475903f470fd7b1432867f6be50043a573df911cc92da7
"""AC-CFG-006: load_target registers credential secrets with dmt-logging.

Covers: R-CFG-006

The component's dmt-logging dependency is supplied as a faithful stand-in
module written under a fresh temporary repo_root, in flat-module shape
(<repo_root>/gen/dmt-logging/dmt_logging.py), and that repo_root is passed
to load_target. The stand-in keeps its secret set in a file the test
controls, so the secrets registered by the component are seen by the log
call the test makes whichever module object the component's loader used.
"""
import importlib.util
import io
import json
import sys

import pytest

import project_config

PASSWORD = "pw-Secret-77"
TOKEN = "tok-Secret-88"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fake_dmt_logging_source(secrets_path):
    return (
        "import datetime\n"
        + "import json\n"
        + "import sys\n"
        + "import uuid\n"
        + "\n"
        + "_SECRETS_PATH = " + repr(str(secrets_path)) + "\n"
        + "_LEVELS = ['debug', 'info', 'warn', 'error']\n"
        + "_state = dict(fmt=None, level='info', stream=None, log_path=None,\n"
        + "              invocation_id=uuid.uuid4().hex)\n"
        + "\n"
        + "\n"
        + "def _secrets():\n"
        + "    values = []\n"
        + "    try:\n"
        + "        with open(_SECRETS_PATH, 'r', encoding='utf-8') as handle:\n"
        + "            for line in handle:\n"
        + "                line = line.strip()\n"
        + "                if not line:\n"
        + "                    continue\n"
        + "                value = json.loads(line)\n"
        + "                if isinstance(value, str) and value and value not in values:\n"
        + "                    values.append(value)\n"
        + "    except OSError:\n"
        + "        pass\n"
        + "    values.sort(key=len, reverse=True)\n"
        + "    return values\n"
        + "\n"
        + "\n"
        + "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        + "    _state['fmt'] = fmt\n"
        + "    _state['level'] = level\n"
        + "    _state['stream'] = stream\n"
        + "    _state['log_path'] = log_path\n"
        + "    return None\n"
        + "\n"
        + "\n"
        + "def register_secret(value):\n"
        + "    if value is None or value == '':\n"
        + "        return None\n"
        + "    with open(_SECRETS_PATH, 'a', encoding='utf-8') as handle:\n"
        + "        handle.write(json.dumps(str(value)) + '\\n')\n"
        + "    return None\n"
        + "\n"
        + "\n"
        + "def redact(text):\n"
        + "    for secret in _secrets():\n"
        + "        text = text.replace(secret, '***')\n"
        + "    return text\n"
        + "\n"
        + "\n"
        + "def _clean(value):\n"
        + "    if isinstance(value, str):\n"
        + "        return redact(value)\n"
        + "    return value\n"
        + "\n"
        + "\n"
        + "def log(level, event, msg, **fields):\n"
        + "    if _LEVELS.index(level) < _LEVELS.index(_state['level'] or 'info'):\n"
        + "        return None\n"
        + "    now = datetime.datetime.now(datetime.timezone.utc)\n"
        + "    ts = now.strftime('%Y-%m-%dT%H:%M:%S.') + ('%03d' % (now.microsecond // 1000)) + 'Z'\n"
        + "    record = dict()\n"
        + "    record['ts'] = ts\n"
        + "    record['level'] = level\n"
        + "    record['event'] = event\n"
        + "    record['msg'] = redact(str(msg))\n"
        + "    record['invocation_id'] = _state['invocation_id']\n"
        + "    for key in fields:\n"
        + "        record[key] = _clean(fields[key])\n"
        + "    if _state['fmt'] == 'json':\n"
        + "        line = json.dumps(record, default=str)\n"
        + "    else:\n"
        + "        line = ts + ' ' + level + ' ' + event + ' ' + record['msg']\n"
        + "    line = redact(line)\n"
        + "    stream = _state['stream'] if _state['stream'] is not None else sys.stderr\n"
        + "    stream.write(line + '\\n')\n"
        + "    if _state['log_path']:\n"
        + "        with open(_state['log_path'], 'a', encoding='utf-8') as handle:\n"
        + "            handle.write(line + '\\n')\n"
        + "    return None\n"
        + "\n"
        + "\n"
        + "def invocation_id():\n"
        + "    return _state['invocation_id']\n"
        + "\n"
        + "\n"
        + "def reset():\n"
        + "    _state['fmt'] = None\n"
        + "    _state['level'] = 'info'\n"
        + "    _state['stream'] = None\n"
        + "    _state['log_path'] = None\n"
        + "    _state['invocation_id'] = uuid.uuid4().hex\n"
        + "    with open(_SECRETS_PATH, 'w', encoding='utf-8'):\n"
        + "        pass\n"
        + "    return None\n"
    )


@pytest.fixture
def logging_env(tmp_path):
    """A fresh repo_root holding a stand-in dmt-logging, loaded for the test."""
    repo_root = tmp_path / "repo_root"
    dep_dir = repo_root / "gen" / "dmt-logging"
    dep_dir.mkdir(parents=True)
    secrets_path = tmp_path / "registered_secrets.log"
    secrets_path.write_text("", encoding="utf-8")
    module_path = dep_dir / "dmt_logging.py"
    module_path.write_text(_fake_dmt_logging_source(secrets_path), encoding="utf-8")

    missing = object()
    previous = sys.modules.get("dmt_logging", missing)
    module = load_module(str(module_path), "dmt_logging")
    try:
        yield repo_root, module
    finally:
        if previous is missing:
            sys.modules.pop("dmt_logging", None)
        else:
            sys.modules["dmt_logging"] = previous


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        + "  target: prod\n"
        + "  outputs:\n"
        + "    prod:\n"
        + "      type: postgres\n"
        + "      schema: core\n"
        + "      password: " + json.dumps(PASSWORD) + "\n"
        + "      token: " + json.dumps(TOKEN) + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_ac_cfg_006_logged_line_contains_neither_secret(tmp_path, logging_env):
    repo_root, dmt_logging = logging_env

    # Given dmt-logging configured in json format to a buffer
    buffer = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buffer)

    # ... a minimal project "shop" with a profiles.yml in its directory
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    project = project_config.load_project(str(project_dir))

    # When load_target selects prod
    target = project_config.load_target(
        project,
        profiles_dir=str(project_dir),
        target="prod",
        repo_root=str(repo_root),
    )
    assert field(target, "target_name") == "prod"
    assert field(target, "type") == "postgres"
    assert field(target, "schema") == "core"

    # ... and then dmt-logging log("info", "e", "<password> <token>") is called
    dmt_logging.log("info", "e", PASSWORD + " " + TOKEN)

    # Then the logged line contains neither secret
    output = buffer.getvalue()
    event_lines = []
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("event") == "e":
            event_lines.append(line)
    assert len(event_lines) == 1, "expected exactly one logged line for event 'e'"

    logged = event_lines[0]
    assert PASSWORD not in logged
    assert TOKEN not in logged

    # No other line written to the buffer leaks a secret either.
    assert PASSWORD not in output
    assert TOKEN not in output