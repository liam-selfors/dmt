# AC-DOCS-006

Covers: R-DOCS-001
Kind: generated-test

```gherkin
Given a manifest with one entity and project_name "shop"
When generate(manifest, <tmp>/docs) is called
Then index.html contains, in this order, "<script type=\"module\">\n" + erd-viewer-render asset_text() + "\ninit(document);\n</script>", the same for erd-viewer-interact asset_text(), and the same for the text of gen/docs-site/static/page.js; it contains '<button id="dmt-export">Export SVG</button>'; and it contains no "DMT.createViewer"
```
