"""dmt logging: text or JSON log events with secret redaction."""

import json
import os
import re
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
    _secrets.add(json.dumps(value, ensure_ascii=False)[1:-1])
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


def _mask_fields(value):
    if isinstance(value, dict):
        return {
            k: (_MASK if str(k).lower() in _SENSITIVE_KEYS else _mask_fields(v))
            for k, v in value.items()
        }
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
    record.update(_mask_fields(fields))
    return redact(json.dumps(record, ensure_ascii=False, default=str))


def _text_line(now, level, msg):
    prefix = f"{level.upper()}: " if level in ("warn", "error") else ""
    return redact(f"{now.strftime('%H:%M:%S')}  {prefix}{msg}")


def _write_stream(line):
    stream = _stream if _stream is not None else sys.stderr
    stream.write(line + "\n")


def _line_for_stream(now, level, event, msg, fields):
    if _fmt == "json":
        return _json_line(now, level, event, msg, fields)
    return _text_line(now, level, msg)


def log(level, event, msg, **fields):
    now = datetime.now(timezone.utc)
    if _LEVELS[level] >= _LEVELS[_level]:
        _write_stream(_line_for_stream(now, level, event, msg, fields))
    if _log_path is not None:
        try:
            path = Path(_log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(_json_line(now, level, event, msg, fields) + "\n")
        except Exception as exc:
            warn_msg = f"cannot write log file {_log_path}: {exc}"
            _write_stream(
                _line_for_stream(
                    datetime.now(timezone.utc), "warn", "log.file_error", warn_msg, {}
                )
            )
