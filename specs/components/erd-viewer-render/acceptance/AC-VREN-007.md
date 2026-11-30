# AC-VREN-007

Covers: R-VREN-006
Kind: llm-judge

Wiring a live page cannot be called from a test: `init` takes the DOM.

```gherkin
Given the asset's init(document) function
When it is read against the init paragraph of interface/assets/viewer.js.md
Then it reads #dmt-data, renders scene and minimap into #dmt-erd through one requestAnimationFrame per change, feeds wheel, drag, size, minimap clicks and dmt:viewer events to reduce, attaches a click listener to each rendered .dmt-node after every render that dispatches dmt:select with its data-id and shift, handles dmt:export with exportSvg, registers the wheel listener with {passive: false} and calls preventDefault in it, takes wheel offsets from pointerOffset(clientX, clientY, the scene host's getBoundingClientRect()), and contains no comparison, logical or arithmetic operator, boolean literal (other than that one options object, which may be written inline or as a module constant) or condition
```
