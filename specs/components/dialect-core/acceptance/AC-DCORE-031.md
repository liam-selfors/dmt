# AC-DCORE-031

Covers: R-DCORE-021
Kind: generated-test

```gherkin
Given d = BaseDialect(), Pg, a BaseDialect subclass whose fold_identifier returns name.lower(), p = Pg() with quoting off, and q = p.with_stored_names({"Sales"})
When stored names are asked for
Then d.stored_name("Sales") is "Sales", p.stored_name("Sales") is "sales", p.stored_name("sales") is "sales", p.stored_name("My Sales") is "My Sales", p.stored_name("select") is "select", q.stored_name("Sales") is "Sales", q.stored_name("Other") is "other", and with quoting on Pg's stored_name("Sales") is "Sales"
```
