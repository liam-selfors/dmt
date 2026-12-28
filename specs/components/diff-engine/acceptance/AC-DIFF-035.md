# AC-DIFF-035

Covers: R-DIFF-007
Kind: generated-test

```gherkin
Given Pg, a BaseDialect subclass whose name is "postgres" (so expressions parse with sqlglot's postgres dialect), with constraint_names true, and catalog table core.t with column k (string(5)) and the check ck_k "((k)::text = 'a'::text)"
And a previous whose core.t has the check ck_k "k = 'a'"
When diff is called with a desired check ck_k "((k)::text = 'a'::text)", mode native
Then there is no change
When the desired check ck_k is "k = 'b'"
Then there is a drop_constraint and an add_constraint for ck_k
```
