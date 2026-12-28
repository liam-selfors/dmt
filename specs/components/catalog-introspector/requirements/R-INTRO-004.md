# R-INTRO-004

**R-INTRO-004** — With an empty `schemas` list, `introspect` MUST run no query and call neither `introspection_queries` nor `build_catalog`, and MUST return a catalog `Manifest` with no nodes, `project_name` `None` and `metadata` from `new_metadata`. An empty list of schemas in a query is not valid SQL on PostgreSQL (liam-selfors/dmt#89).
