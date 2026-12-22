# R-LAY-005

**R-LAY-005** — Node positions and the component and layout bounds MUST be computed exactly as the "Placement" rules of `interface/data/Layout.md` state, components then being stacked per R-LAY-004 (LR: each later component offset in y by the previous heights plus 80; TB: in x by widths plus 80), with `width`/`height` the overall bounds of every node rectangle and every route point.
