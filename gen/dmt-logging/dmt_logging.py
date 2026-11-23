"""dmt logging: text or JSON-lines log events with secret redaction."""

import datetime
import json
import os
import sys
import uuid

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
_secrets_ordered = []
_invocation_id = None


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
    global _secrets_ordered
    if len(value) < 4:
        return
    _secrets.add(value)
    _secrets_ordered = sorted(_secrets, key=len, reverse=True)


def redact(text):
    for secret in _secrets_ordered:
        text = text.replace(secret, _MASK)
    return text


def invocation_id():
    global _invocation_id
    if _invocation_id is None:
        _invocation_id = str(uuid.uuid4())
    return _invocation_id


def reset():
    global _fmt, _level, _stream, _log_path, _secrets, _secrets_ordered, _invocation_id
    _fmt = "text"
    _level = "info"
    _stream = None
    _log_path = None
    _secrets = set()
    _secrets_ordered = []
    _invocation_id = None


def _mask_sensitive(value):
    if isinstance(value, dict):
        return {
            k: (_MASK if str(k).lower() in _SENSITIVE_KEYS else _mask_sensitive(v))
            for k, v in value.items()
        }
    return value


def _json_line(now, level, event, msg, fields):
    ts = now.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (now.microsecond // 1000)
    record = {
        "ts": ts,
        "level": level,
        "event": event,
        "msg": msg,
        "invocation_id": invocation_id(),
    }
    for name, value in fields.items():
        record[name] = _MASK if name.lower() in _SENSITIVE_KEYS else _mask_sensitive(value)
    return redact(json.dumps(record, default=str, ensure_ascii=False))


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


def log(level, event, msg, **fields):
    try:
        now = datetime.datetime.now(datetime.timezone.utc)
        if _LEVELS[level] >= _LEVELS[_level]:
            _write_stream(now, level, event, msg, fields)
        if _log_path is not None:
            try:
                parent = os.path.dirname(_log_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(_log_path, "a", encoding="utf-8") as fh:
                    fh.write(_json_line(now, level, event, msg, fields) + "\n")
            except Exception as exc:
                _write_stream(
                    datetime.datetime.now(datetime.timezone.utc),
                    "warn",
                    "log.file_error",
                    "failed to write log file %s: %s" % (_log_path, exc),
                    {},
                )
    except Exception:
        pass
