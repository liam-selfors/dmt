"""dmt logging: text or JSON-lines log events with secret redaction."""

import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

_LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}
_FORMATS = ("text", "json")
_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "token",
        "private_key",
        "private_key_passphrase",
        "client_secret",
        "secret",
        "keyfile_json",
    }
)
_MASK = "***"

_fmt = "text"
_level = "info"
_stream = None
_log_path = None
_secrets = set()
_secret_re = None
_invocation_id = str(uuid.uuid4())


def configure(*, fmt=None, level="info", stream=None, log_path=None):
    global _fmt, _level, _stream, _log_path
    if fmt is not None and fmt not in _FORMATS:
        raise ValueError(f"unknown log format: {fmt!r}")
    if level not in _LEVELS:
        raise ValueError(f"unknown log level: {level!r}")
    if fmt is None:
        env = os.environ.get("DMT_LOG_FORMAT")
        fmt = env if env in _FORMATS else "text"
    _fmt = fmt
    _level = level
    _stream = stream
    _log_path = log_path


def register_secret(value):
    global _secret_re
    if len(value) < 4:
        return
    _secrets.add(value)
    ordered = sorted(_secrets, key=len, reverse=True)
    _secret_re = re.compile("|".join(re.escape(s) for s in ordered))


def redact(text):
    if _secret_re is None:
        return text
    return _secret_re.sub(_MASK, text)


def invocation_id():
    return _invocation_id


def reset():
    global _fmt, _level, _stream, _log_path, _secret_re, _invocation_id
    _fmt = "text"
    _level = "info"
    _stream = None
    _log_path = None
    _secrets.clear()
    _secret_re = None
    _invocation_id = str(uuid.uuid4())


def _mask_sensitive(value):
    if isinstance(value, dict):
        return {
            k: (_MASK if str(k).lower() in _SENSITIVE_KEYS else _mask_sensitive(v))
            for k, v in value.items()
        }
    return value


def _redact_deep(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {_redact_deep(k): _redact_deep(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_deep(v) for v in value]
    return value


def _json_line(now, level, event, msg, fields):
    ts = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    record = {
        "ts": ts,
        "level": level,
        "event": event,
        "msg": msg,
        "invocation_id": _invocation_id,
    }
    for name, value in fields.items():
        record[name] = _MASK if name.lower() in _SENSITIVE_KEYS else _mask_sensitive(value)
    line = json.dumps(
        _redact_deep(record),
        ensure_ascii=False,
        default=lambda o: redact(str(o)),
    )
    return redact(line)


def _text_line(now, level, msg):
    prefix = f"{level.upper()}: " if level in ("warn", "error") else ""
    return redact(f"{now.strftime('%H:%M:%S')}  {prefix}{msg}")


def _write_stream(now, level, event, msg, fields):
    if _fmt == "json":
        line = _json_line(now, level, event, msg, fields)
    else:
        line = _text_line(now, level, msg)
    stream = _stream if _stream is not None else sys.stderr
    try:
        stream.write(line + "\n")
        stream.flush()
    except Exception:
        pass


def log(level, event, msg, **fields):
    now = datetime.now(timezone.utc)
    if _LEVELS[level] >= _LEVELS[_level]:
        _write_stream(now, level, event, msg, fields)
    if _log_path is not None:
        try:
            path = Path(_log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(_json_line(now, level, event, msg, fields) + "\n")
        except Exception as exc:
            _write_stream(
                now,
                "warn",
                "log.file_sink.failed",
                f"failed to write log file {_log_path}: {exc}",
                {},
            )
