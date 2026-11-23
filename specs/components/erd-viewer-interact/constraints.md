# ERD Viewer Interaction — Non-Functional Constraints

- **No third-party JavaScript.** One ES module, no imports, offline, no
  build step.
- **Performance.** `search` over 2000 nodes of 30 columns returns in
  under 50 ms under node.
- **No Python imports of its dependencies.** `erd-graph` and
  `erd-layout` are dependencies only for the `ErdGraph` and `Layout`
  shapes the asset consumes; `erd-viewer-render` for the `dmt:viewer`
  events it accepts.
