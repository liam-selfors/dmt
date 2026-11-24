"""ERD viewer interaction: the browser-side explorer asset ``static/explorer.js``."""

from pathlib import Path

_ASSET = Path(__file__).resolve().parent / "static" / "explorer.js"


def asset_text() -> str:
    """Return the UTF-8 text of ``static/explorer.js`` unchanged."""
    return _ASSET.read_bytes().decode("utf-8")
