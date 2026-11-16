# R-GRAPH-005

**R-GRAPH-005** — `neighborhood(m, ids, up=a, down=b)` MUST return the sorted unique ids of: every node in `ids`; every node reachable from one of them by following at most `a` edges forward (towards referenced nodes, "parents"); and every node reachable by following at most `b` edges backward (towards referencing nodes, "children"). `None` means unlimited. Unknown ids MUST raise `GraphError`.
