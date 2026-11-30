# Library

```
asset_text() -> str
stylesheet() -> str
```

`asset_text()` returns the UTF-8 text of the asset
`gen/erd-viewer-render/static/viewer.js`, located from this module's own
file, for a page that inlines it as `<script type="module">` followed by
`init(document);`. `stylesheet()` returns CSS defining the classes
`dmt-viewer`, `dmt-node`, `dmt-edge`, `dmt-marker`, `dmt-title`,
`dmt-col`, `dmt-minimap`, `dmt-minimap-view`, `chg-added` (green),
`chg-changed` (amber), `chg-dropped` (red, dashed), `dmt-dim` (opacity
0.15) and `dmt-highlight`, and lays out the hosts `init` creates:
`dmt-viewer-host` (`position: relative; overflow: hidden`),
`dmt-scene` (`position: absolute; inset: 0`) and `dmt-minimap-host`
(`position: absolute; right: 8px; bottom: 8px`), so the scene fills its
host and the minimap sits inside its bottom-right corner.
