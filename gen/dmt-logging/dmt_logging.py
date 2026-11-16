"""dmt logging: text or JSON-lines log events with secret redaction."""

import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

_LEVELS = ("debug", "info", "warn", "error")
_FORMATS = ("text", "json")
_SENSITIVE_KEYS = frozenset(
    (
        "password",
        "token",
        "private_key",
        "private_key_passphrase",
        "client_secret",
        "secret",
        "keyfile_json",
    )
)
_MASK = "***"

_state = {}


def _initial_state():
    return {
        "fmt": "text",
        "level": "info",
        "stream": None,
        "log_path": None,
        "secrets": set(),
        "pattern": None,
        "invocation_id": str(uuid.uuid4()),
    }


def reset():
    _state.clear()
    _state.update(_initial_state())


reset()


def configure(*, fmt=None, level="info", stream=None, log_path=None):
    if fmt not in ("text", "json", None):
        raise ValueError("unknown log format: %r" % (fmt,))
    if level not in _LEVELS:
        raise ValueError("unknown log level: %r" % (level,))
    if fmt is None:
        env = os.environ.get("DMT_LOG_FORMAT")
        fmt = env if env in _FORMATS else "text"
    _state["fmt"] = fmt
    _state["level"] = level
    _state["stream"] = stream
    _state["log_path"] = log_path


def register_secret(value):
    if len(value) < 4:
        return
    _state["secrets"].add(value)
    ordered = sorted(_state["secrets"], key=len, reverse=True)
    _state["pattern"] = re.compile("|".join(re.escape(s) for s in ordered))


def redact(text):
    pattern = _state["pattern"]
    if pattern is None:
        return text
    return pattern.sub(_MASK, text)


def invocation_id():
    return _state["invocation_id"]


def _mask_sensitive(value):
    if isinstance(value, dict):
        return {
            k: (_MASK if str(k).lower() in _SENSITIVE_KEYS else _mask_sensitive(v))
            for k, v in value.items()
        }
    return value


def _redact_strings(value):
    if isinstance(value, dict):
        return {_redact_strings(k): _redact_strings(v) for k, v in value.items()}
    if isinstance(value, str):
        return redact(value)
    return value


def _json_line(now, level, event, msg, fields):
    record = {
        "ts": now.strftime("%Y-%m-%dT%H:%M:%S.")
        + "%03dZ" % (now.microsecond // 1000),
        "level": level,
        "event": event,
        "msg": msg,
        "invocation_id": _state["invocation_id"],
    }
    for name, value in fields.items():
        if name.lower() in _SENSITIVE_KEYS:
            record[name] = _MASK
        else:
            record[name] = _mask_sensitive(value)
    record = _redact_strings(record)
    line = json.dumps(record, default=lambda o: redact(str(o)))
    return redact(line)


def _text_line(now, level, msg):
    prefix = now.strftime("%H:%M:%S") + "  "
    if level in ("warn", "error"):
        prefix += level.upper() + ": "
    return redact(prefix + msg)


def _stream_write(line):
    stream = _state["stream"]
    if stream is None:
        stream = sys.stderr
    stream.write(line + "\n")
    stream.flush()


def _emit_stream(now, level, event, msg, fields):
    if _state["fmt"] == "json":
        _stream_write(_json_line(now, level, event, msg, fields))
    else:
        _stream_write(_text_line(now, level, msg))


def log(level, event, msg, **fields):
    now = datetime.now(timezone.utc)
    if _LEVELS.index(level) >= _LEVELS.index(_state["level"]):
        _emit_stream(now, level, event, msg, fields)
    log_path = _state["log_path"]
    if log_path is not None:
        try:
            line = _json_line(now, level, event, msg, fields)
            path = Path(log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception as exc:
            _emit_stream(
                datetime.now(timezone.utc),
                "warn",
                "log.file_sink.failed",
                "could not write log file %s: %s" % (log_path, exc),
                {},
            )
