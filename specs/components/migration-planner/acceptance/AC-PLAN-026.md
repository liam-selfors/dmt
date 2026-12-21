# AC-PLAN-026

Covers: R-PLAN-002
Kind: generated-test

The dialect is a BaseDialect subclass whose alter_column_type(self, n, c, *, old=None) appends (c.name, None if old is None else (old.name, old.type)) to a list and returns what BaseDialect returns.

```gherkin
Given a catalog table core.t with column CODE string(10), and a manifest whose core.t has column code string(20)
When plan is called
Then the list holds exactly ("code", ("CODE", "string(10)")), and no step has kind rebuild_table
Given that catalog, and a manifest whose core.t has column label string(20) with renamed_from code
When plan is called
Then the list, emptied before the call, holds exactly ("label", ("CODE", "string(10)"))
```
