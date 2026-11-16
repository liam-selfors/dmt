import importlib.util
import io
import json
import os
import sys
import uuid

import project_config


PW = "pw-Secret-77"
TOK = "tok-Secret-88"


FAKE_LOGGING_TEMPLATE = '''
import json as _json
import sys as _sys
import uuid as _uuid
from datetime import datetime as _dt, timezone as _tz

_SECRETS_FILE = {secrets_file!r}
_CALLS_FILE = {calls_file!r}

_state = {{"fmt": "text", "level": "info", "stream": None, "log_path": None,
           "invocation_id": _uuid.uuid4().hex}}

_LEVELS = {{"debug": 10, "info": 20, "warn": 30, "error": 40}}


def _record_call(name, payload):
    with open(_CALLS_FILE, "a", encoding="utf-8") as fh:
        fh.write(_json.dumps({{"call": name, "args": payload}}) + "\\n")


def _secrets():
    try:
        with open(_SECRETS_FILE, "r", encoding="utf-8") as fh:
            return [_json.loads(line) for line in fh if line.strip()]
    except FileNotFoundError:
        return []


def configure(*, fmt=None, level="info", stream=None, log_path=None):
    _state["fmt"] = fmt or "text"
    _state["level"] = level
    _state["stream"] = stream
    _state["log_path"] = log_path
    _record_call("configure", {{"fmt": fmt, "level": level}})
    return None


def register_secret(value):
    _record_call("register_secret", {{"value": value}})
    if isinstance(value, str) and value:
        with open(_SECRETS_FILE, "a", encoding="utf-8") as fh:
            fh.write(_json.dumps(value) + "\\n")
    return None


def redact(text):
    out = text
    for s in sorted(_secrets(), key=len, reverse=True):
        if s:
            out = out.replace(s, "***")
    return out


def invocation_id():
    return _state["invocation_id"]


def reset():
    _state.update({{"fmt": "text", "level": "info", "stream": None,
                    "log_path": None, "invocation_id": _uuid.uuid4().hex}})
    try:
        open(_SECRETS_FILE, "w").close()
    except OSError:
        pass
    return None


def log(level, event, msg, **fields):
    if _LEVELS.get(level, 20) < _LEVELS.get(_state["level"], 20):
        return None
    ts = _dt.now(_tz.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \\
        "%03dZ" % (_dt.now(_tz.utc).microsecond // 1000)
    stream = _state["stream"] if _state["stream"] is not None else _sys.stderr
    if _state["fmt"] == "json":
        rec = {{"ts": ts, "level": level, "event": event, "msg": msg,
                "invocation_id": _state["invocation_id"]}}
        for k, v in fields.items():
            rec[k] = v
        line = _json.dumps(rec)
    else:
        line = "%s %s %s %s" % (ts, level, event, msg)
    stream.write(redact(line) + "\\n")
    return None
'''


def _load_from_path(module_name, path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_ac_cfg_006_credentials_registered_as_secrets(tmp_path):
    # Fake repo root with a flat fake dmt-logging dependency.
    repo_root = tmp_path / "repo"
    fake_dir = repo_root / "gen" / "dmt-logging"
    fake_dir.mkdir(parents=True)
    secrets_file = str(tmp_path / "secrets.jsonl")
    calls_file = str(tmp_path / "calls.jsonl")
    fake_path = fake_dir / "dmt_logging.py"
    fake_path.write_text(
        FAKE_LOGGING_TEMPLATE.format(secrets_file=secrets_file, calls_file=calls_file),
        encoding="utf-8",
    )

    # The test's own handle on the (file-state-sharing) fake logging module.
    test_mod_name = "dmt_logging_test_handle_" + uuid.uuid4().hex
    dmt_logging = _load_from_path(test_mod_name, str(fake_path))
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", stream=buf)

    # Minimal project "shop" with profiles.yml in its directory.
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: prod\n"
        "  outputs:\n"
        "    prod:\n"
        "      type: postgres\n"
        "      schema: core\n"
        "      host: localhost\n"
        "      user: shop_user\n"
        "      dbname: shop\n"
        "      password: \"" + PW + "\"\n"
        "      token: \"" + TOK + "\"\n",
        encoding="utf-8",
    )

    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(
        project,
        profiles_dir=str(project_dir),
        target="prod",
        repo_root=str(repo_root),
    )

    def field(value, name):
        return value[name] if isinstance(value, dict) else getattr(value, name)

    assert field(target, "target_name") == "prod"

    # The fake dependency was actually invoked via register_secret.
    assert os.path.exists(calls_file), "fake dmt-logging was never invoked"
    with open(calls_file, "r", encoding="utf-8") as fh:
        calls = [json.loads(line) for line in fh if line.strip()]
    registered = [c["args"]["value"] for c in calls if c["call"] == "register_secret"]
    assert PW in registered
    assert TOK in registered

    dmt_logging.log("info", "e", PW + " " + TOK)

    output = buf.getvalue()
    lines = [l for l in output.splitlines() if l.strip()]
    assert lines, "nothing was logged"
    line = lines[-1]
    assert PW not in line
    assert TOK not in line