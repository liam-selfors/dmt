# R-LAY-002

**R-LAY-002** — Layers MUST be assigned so a node with no outgoing edges (it references nothing in the graph) is in layer 0 and every other node is one layer after the furthest layer of the nodes it references, ignoring edges that close a cycle (edges inside a strongly connected component, which are ranked as if absent) and self-edges.
