"""FastAPI Runtime: provides the text of the ``runtime.py`` module.

The module text lives next to this file as an ordinary Python module,
``runtime.py``, and is read as a file; it is never imported here.
"""

from pathlib import Path

__all__ = ["runtime_source"]

_RUNTIME_PATH = Path(__file__).with_name("runtime.py")


def runtime_source() -> str:
    """Return the text of ``runtime.py``, the same on every call."""
    return _RUNTIME_PATH.read_text(encoding="utf-8")
