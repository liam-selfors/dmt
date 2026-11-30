"""ERD viewer interaction: the browser-side exploration asset ``static/explorer.js``."""

from pathlib import Path


def asset_text() -> str:
    """Return the UTF-8 text of ``static/explorer.js``, located from this module's own file."""
    path = Path(__file__).resolve().parent / "static" / "explorer.js"
    return path.read_bytes().decode("utf-8")
