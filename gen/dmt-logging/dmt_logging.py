"""dmt logging: text or JSON log events with secret redaction."""

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

_LEVELS = {"debug": 0, "info": 1, "warn": 2, "error": 3}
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
_ordered_secrets = ()
_invocation_id = str(uuid.uuid4())


def configure(*, fmt=None, level="info", stream=None, log_path=None):
    global _fmt, _level, _stream, _log_path
    if fmt is not None and fmt not in _FORMATS:
        raise ValueError("unknown log format: %r" % (fmt,))
    if level not in _LEVELS:
        raise ValueError("unknown log level: %r" % (level,))
    if fmt is None:
        env = os.environ.get("DMT_LOG_FORMAT")
        fmt = env if env in _FORMATS else "text"
    _fmt = fmt
    _level = level
    _stream = stream
    _log_path = log_path


def register_secret(value):
    global _ordered_secrets
    if len(value) < 4:
        return
    _secrets.add(value)
    _ordered_secrets = tuple(sorted(_secrets, key=len, reverse=True))


def redact(text):
    for secret in _ordered_secrets:
        text = text.replace(secret, _MASK)
    return text


def invocation_id():
    return _invocation_id


def reset():
    global _fmt, _level, _stream, _log_path, _secrets, _ordered_secrets, _invocation_id
    _fmt = "text"
    _level = "info"
    _stream = None
    _log_path = None
    _secrets = set()
    _ordered_secrets = ()
    _invocation_id = str(uuid.uuid4())


def _mask_sensitive(value):
    if isinstance(value, dict):
        return {
            k: (_MASK if str(k).lower() in _SENSITIVE_KEYS else _mask_sensitive(v))
            for k, v in value.items()
        }
    return value


def _clean(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _json_line(now, level, event, msg, fields):
    record = {
        "ts": now.strftime("%Y-%m-%dT%H:%M:%S.")
        + "%03dZ" % (now.microsecond // 1000),
        "level": level,
        "event": event,
        "msg": msg,
        "invocation_id": _invocation_id,
    }
    for name, value in fields.items():
        if name.lower() in _SENSITIVE_KEYS:
            record[name] = _MASK
        else:
            record[name] = _mask_sensitive(value)
    line = json.dumps(
        _clean(record), ensure_ascii=False, default=lambda o: redact(str(o))
    )
    return redact(line)


def _text_line(now, level, msg):
    prefix = level.upper() + ": " if level in ("warn", "error") else ""
    return redact(now.strftime("%H:%M:%S") + "  " + prefix + str(msg))


def _write_stream(now, level, event, msg, fields):
    stream = _stream if _stream is not None else sys.stderr
    if _fmt == "json":
        line = _json_line(now, level, event, msg, fields)
    else:
        line = _text_line(now, level, msg)
    stream.write(line + "\n")
    stream.flush()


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
        except OSError as exc:
            _write_stream(
                datetime.now(timezone.utc),
                "warn",
                "log.file_sink.failed",
                "could not write log file %s: %s" % (_log_path, exc),
                {},
            )
