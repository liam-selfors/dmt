# ERD Viewer Rendering — Non-Functional Constraints

- **No third-party JavaScript.** Plain ES2020, no build step, no network
  access; works offline from a `file://` page.
- **Browsers:** current Chrome, Edge, Firefox and Safari.
- **Performance.** Rendering 2000 nodes stays interactive: nodes outside
  the viewport are skipped on redraw (culling), and redraws are batched
  with `requestAnimationFrame`.
- **Tests** run the module under `node` (v18+); the pure helpers MUST
  NOT touch `document` or `window` at load time.
