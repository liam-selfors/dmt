# ERD Viewer Interaction — Non-Functional Constraints

- **No third-party JavaScript.** Plain ES2020, offline, no build step.
- **Tests** run the module under `node`; pure helpers MUST NOT touch
  `document` or `window` at load time.
- **Performance.** `search` over 2000 nodes of 30 columns returns in
  under 50 ms under node.
- **No Python imports of its dependencies.** `erd-graph` and
  `erd-layout` are dependencies only for the `ErdGraph` and `Layout`
  shapes the JavaScript consumes; the module returns source text.
