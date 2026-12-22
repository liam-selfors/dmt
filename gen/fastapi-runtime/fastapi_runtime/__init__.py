"""The text of runtime.py, the module every generated API package carries."""

from pathlib import Path

_SOURCE = Path(__file__).with_name("runtime.py")


def runtime_source() -> str:
    """Return the text of runtime.py."""
    return _SOURCE.read_text(encoding="utf-8")
