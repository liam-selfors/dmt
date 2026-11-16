# R-INTRO-002

**R-INTRO-002** — `introspect` MUST call `dialect.introspection_queries(schemas, database)`, run every query with `connection.query`, pass a dict of query name to rows to `dialect.build_catalog`, and return the result with `metadata` from `manifest-types` `new_metadata`. A `QueryError` MUST propagate unchanged.
