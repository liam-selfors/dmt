# R-GRAPH-002

**R-GRAPH-002** — `deploy_order(m)` MUST return every node of `m` whose `resource_type` is `entity`, each exactly once, such that for every edge between two entities that are not in the same strongly connected component, the referenced entity comes first. Among entities whose prerequisites are all placed, the one with the smallest unique id (string order) MUST come next.
