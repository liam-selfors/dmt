# AC-VREN-006

Covers: R-VREN-005
Kind: generated-test

```gherkin
Given the module erd_viewer_render
When asset_text() and stylesheet() are called
Then asset_text() equals the text of gen/erd-viewer-render/static/viewer.js read as UTF-8, and stylesheet() contains the selectors .dmt-viewer, .dmt-node, .dmt-edge, .dmt-marker, .dmt-title, .dmt-col, .dmt-minimap, .dmt-minimap-view, .chg-added, .chg-changed, .chg-dropped, .dmt-dim, .dmt-highlight, .dmt-viewer-host, .dmt-scene and .dmt-minimap-host
```
