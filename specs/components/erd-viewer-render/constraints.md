# ERD Viewer Rendering — Non-Functional Constraints

- **No third-party JavaScript.** One ES module, no imports, no build
  step, no network access; works offline from a `file://` page.
- **Browsers:** current Chrome, Edge, Firefox and Safari.
- **Performance.** Rendering 2000 nodes stays interactive: only the ids
  `visibleIds` returns are drawn (culling), and redraws are batched
  with `requestAnimationFrame` in `init`.
- **No Python imports of its dependencies.** `erd-graph` and
  `erd-layout` are dependencies only for the `ErdGraph` and `Layout`
  shapes the asset consumes.
