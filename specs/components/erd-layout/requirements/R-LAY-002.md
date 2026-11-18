# R-LAY-002

**R-LAY-002** — Layers MUST be assigned per strongly connected component (a single node, or the members of a foreign key cycle): every member of a component gets the same layer, which is 0 when no member references a node outside the component, and otherwise one more than the largest layer of those referenced outside nodes. Self-edges and edges between members of the same component MUST NOT affect layering.
