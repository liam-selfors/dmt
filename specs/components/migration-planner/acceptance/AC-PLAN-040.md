# AC-PLAN-040

Covers: R-PLAN-023
Kind: generated-test

```gherkin
Given a BaseDialect subclass named "lake" whose capabilities set index_blocks_alter true, and a catalog table core.t with the columns id integer and note string (both nullable), the index ix_id on [id] and meta.unmodelled [{"kind": "index", "name": "ix_lower", "reason": "an expression or partial index can't be modelled yet"}]
When plan is called with a manifest whose core.t has the same columns, note not nullable, and the index ix_id
Then it raises PlanError with messages ["core.t: lake can't change a table that has an index, and the model can't hold ix_lower; drop it by hand first"]
When the manifest's core.t instead keeps note nullable and adds the nullable column extra string
Then plan returns one additive change, and unmanaged is ["index ix_lower on core.t"]
```
