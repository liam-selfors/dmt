# AC-VINT-008

Covers: R-VINT-004
Kind: generated-test

```gherkin
Given the module erd_viewer_interact
When asset_text() is called
Then it equals the text of gen/erd-viewer-interact/static/explorer.js read as UTF-8
```
