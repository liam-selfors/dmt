"""ERD viewer rendering: the browser-side asset and its stylesheet."""

import os

_STYLESHEET = """\
.dmt-viewer-host{position:relative;overflow:hidden}
.dmt-scene{position:absolute;inset:0}
.dmt-minimap-host{position:absolute;right:8px;bottom:8px;background:#ffffff;border:1px solid #bcccdc}
.dmt-viewer{display:block;cursor:grab;user-select:none}
.dmt-node{cursor:pointer}
.dmt-node rect{stroke:#334e68;stroke-width:1}
.dmt-edge{fill:none}
.dmt-edge path{fill:none;stroke:#627d98;stroke-width:1.5}
.dmt-marker{fill:none;stroke:#627d98;stroke-width:1.5}
.dmt-title{font:bold 13px sans-serif;fill:#102a43}
.dmt-col{font:12px sans-serif;fill:#334e68}
.dmt-minimap{display:block}
.dmt-minimap rect{fill:#bcccdc}
.dmt-minimap-view{fill:rgba(51,78,104,0.15);stroke:#d64545;stroke-width:1}
.dmt-minimap rect.dmt-minimap-view{fill:rgba(51,78,104,0.15);stroke:#d64545}
.chg-added{stroke:#2f9e44}
.dmt-node.chg-added rect,.dmt-edge.chg-added path{stroke:#2f9e44;stroke-width:2}
.chg-changed{stroke:#f0a202}
.dmt-node.chg-changed rect,.dmt-edge.chg-changed path{stroke:#f0a202;stroke-width:2}
.chg-dropped{stroke:#d64545;stroke-dasharray:6 4}
.dmt-node.chg-dropped rect,.dmt-edge.chg-dropped path{stroke:#d64545;stroke-width:2;stroke-dasharray:6 4}
.dmt-dim{opacity:0.15}
.dmt-highlight{opacity:1}
.dmt-node.dmt-highlight rect{stroke:#f0b429;stroke-width:3}
"""


def asset_text():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "viewer.js")
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def stylesheet():
    return _STYLESHEET
