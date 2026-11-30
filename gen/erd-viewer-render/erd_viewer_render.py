"""ERD viewer rendering: the browser-side viewer asset and its stylesheet."""

from pathlib import Path

_ASSET = Path(__file__).resolve().parent / "static" / "viewer.js"

_CSS = """.dmt-viewer-host{position:relative;overflow:hidden}
.dmt-scene{position:absolute;inset:0}
.dmt-minimap-host{position:absolute;right:8px;bottom:8px}
.dmt-viewer{display:block;background:#f8fafc;cursor:grab;user-select:none}
.dmt-node{cursor:pointer}
.dmt-node rect{stroke:#334e68;stroke-width:1}
.dmt-edge{fill:none}
.dmt-edge path{fill:none;stroke:#627d98;stroke-width:1.5}
.dmt-marker{fill:none;stroke:#627d98;stroke-width:1.5}
.dmt-title{font:bold 13px sans-serif;fill:#102a43}
.dmt-col{font:12px sans-serif;fill:#334e68}
.dmt-minimap{display:block;background:#ffffff;border:1px solid #bcccdc}
.dmt-minimap rect{fill:#9fb3c8}
.dmt-minimap-view{fill:rgba(51,78,104,0.15);stroke:#334e68;stroke-width:1}
.dmt-minimap rect.dmt-minimap-view{fill:rgba(51,78,104,0.15);stroke:#334e68}
.chg-added{stroke:#2f9e44}
.dmt-node.chg-added rect,.dmt-edge.chg-added path{stroke:#2f9e44;stroke-width:2}
.chg-changed{stroke:#f08c00}
.dmt-node.chg-changed rect,.dmt-edge.chg-changed path{stroke:#f08c00;stroke-width:2}
.chg-dropped{stroke:#e03131;stroke-dasharray:6 4}
.dmt-node.chg-dropped rect,.dmt-edge.chg-dropped path{stroke:#e03131;stroke-width:2;stroke-dasharray:6 4}
.dmt-dim{opacity:0.15}
.dmt-highlight{opacity:1}
.dmt-node.dmt-highlight rect{stroke:#1971c2;stroke-width:3}
"""


def asset_text() -> str:
    return _ASSET.read_bytes().decode("utf-8")


def stylesheet() -> str:
    return _CSS
