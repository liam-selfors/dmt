# hotdocs-criterion: sha256:53afdfc5d98b403f90060702017b1359685183625c49008630e4810495987d6c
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


def _write_fake_dmt_logging(repo_root, secrets_file, calls_file):
    base = repo_root / "gen" / "dmt-logging"
    base.mkdir(parents=True)
    src = (
        "import json\n"
        "import sys\n"
        "import uuid\n"
        "from datetime import datetime, timezone\n"
        "\n"
        "_SECRETS_FILE = " + repr(str(secrets_file)) + "\n"
        "_CALLS_FILE = " + repr(str(calls_file)) + "\n"
        "_LEVELS = " + repr(["debug", "info", "warn", "error"]) + "\n"
        "_state = " + repr({"fmt": "text", "level": "info", "log_path": None}) + "\n"
        "_stream = [None]\n"
        "_inv = [uuid.uuid4().hex]\n"
        "\n"
        "def _secrets():\n"
        "    try:\n"
        "        with open(_SECRETS_FILE, encoding='utf-8') as f:\n"
        "            return [json.loads(line) for line in f if line.strip()]\n"
        "    except FileNotFoundError:\n"
        "        return []\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    _state['fmt'] = fmt if fmt is not None else 'text'\n"
        "    _state['level'] = level\n"
        "    _state['log_path'] = log_path\n"
        "    _stream[0] = stream\n"
        "    return None\n"
        "\n"
        "def register_secret(value):\n"
        "    with open(_CALLS_FILE, 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps(['register_secret', value]) + '\\n')\n"
        "    if isinstance(value, str) and value:\n"
        "        with open(_SECRETS_FILE, 'a', encoding='utf-8') as f:\n"
        "            f.write(json.dumps(value) + '\\n')\n"
        "    return None\n"
        "\n"
        "def redact(text):\n"
        "    out = text\n"
        "    for s in sorted(_secrets(), key=len, reverse=True):\n"
        "        out = out.replace(s, '***')\n"
        "    return out\n"
        "\n"
        "def invocation_id():\n"
        "    return _inv[0]\n"
        "\n"
        "def reset():\n"
        "    _state['fmt'] = 'text'\n"
        "    _state['level'] = 'info'\n"
        "    _state['log_path'] = None\n"
        "    _stream[0] = None\n"
        "    _inv[0] = uuid.uuid4().hex\n"
        "    return None\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    if _LEVELS.index(level) < _LEVELS.index(_state['level']):\n"
        "        return None\n"
        "    stream = _stream[0] if _stream[0] is not None else sys.stderr\n"
        "    ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'\n"
        "    if _state['fmt'] == 'json':\n"
        "        rec = dict(ts=ts, level=level, event=event, msg=msg, invocation_id=_inv[0])\n"
        "        rec.update(fields)\n"
        "        line = json.dumps(rec)\n"
        "    else:\n"
        "        line = ts + ' ' + level + ' ' + event + ' ' + msg\n"
        "    stream.write(redact(line) + '\\n')\n"
        "    return None\n"
    )
    path = base / "dmt_logging.py"
    path.write_text(src, encoding="utf-8")
    return path


def test_ac_cfg_006_load_target_registers_credential_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    secrets_file = tmp_path / "secrets.jsonl"
    calls_file = tmp_path / "calls.jsonl"
    fake_path = _write_fake_dmt_logging(repo_root, secrets_file, calls_file)

    had_prev = "dmt_logging" in sys.modules
    prev = sys.modules.get("dmt_logging")
    try:
        dmt_logging = load_module(str(fake_path), "dmt_logging")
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
            "  target: prod\n"
            "  outputs:\n"
            "    prod:\n"
            "      type: postgres\n"
            "      schema: core\n"
            "      password: " + repr("pw-Secret-77") + "\n"
            "      token: " + repr("tok-Secret-88") + "\n"
        )
        (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

        project = project_config.load_project(str(project_dir))
        target = project_config.load_target(
            project,
            profiles_dir=str(project_dir),
            target="prod",
            repo_root=str(repo_root),
        )
        assert field(target, "target_name") == "prod"

        dmt_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")

        output = buf.getvalue()
        lines = [line for line in output.splitlines() if line.strip()]
        assert lines, "expected a logged line in the buffer"
        logged = lines[-1]
        assert "pw-Secret-77" not in logged
        assert "tok-Secret-88" not in logged
        assert "pw-Secret-77" not in output
        assert "tok-Secret-88" not in output

        registered = []
        if calls_file.exists():
            for line in calls_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    registered.append(json.loads(line)[1])
        assert "pw-Secret-77" in registered
        assert "tok-Secret-88" in registered
    finally:
        if had_prev:
            sys.modules["dmt_logging"] = prev
        else:
            sys.modules.pop("dmt_logging", None)