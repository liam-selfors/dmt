"""ERD viewer rendering: the browser-side ``static/viewer.js`` asset and its stylesheet."""

from pathlib import Path

_ASSET = Path(__file__).resolve().parent / "static" / "viewer.js"

_CSS = """\
.dmt-viewer { display: block; background: #f8fafc; cursor: grab; user-select: none; }
.dmt-node rect { stroke: #334e68; stroke-width: 1; rx: 4; }
.dmt-node { cursor: pointer; }
.dmt-edge path { fill: none; stroke: #627d98; stroke-width: 1.5; }
.dmt-marker { fill: none; stroke: #627d98; stroke-width: 1.5; }
.dmt-title { font: bold 13px sans-serif; fill: #102a43; }
.dmt-col { font: 12px sans-serif; fill: #334e68; }
.dmt-minimap { display: block; background: #ffffff; border: 1px solid #bcccdc; cursor: pointer; }
.dmt-minimap rect { fill: #d9e2ec; }
.dmt-minimap-view { fill: rgba(51, 78, 104, 0.15); stroke: #334e68; stroke-width: 1; }
.chg-added rect, .chg-added path { stroke: #2f9e44; stroke-width: 2; }
.chg-changed rect, .chg-changed path { stroke: #f08c00; stroke-width: 2; }
.chg-dropped rect, .chg-dropped path { stroke: #e03131; stroke-width: 2; stroke-dasharray: 6 4; }
.dmt-dim { opacity: 0.15; }
.dmt-highlight rect { stroke: #1c7ed6; stroke-width: 3; }
"""


def asset_text() -> str:
    """Return the UTF-8 text of ``static/viewer.js`` unchanged."""
    return _ASSET.read_text(encoding="utf-8")


def stylesheet() -> str:
    """Return the CSS defining every viewer class."""
    return _CSS
