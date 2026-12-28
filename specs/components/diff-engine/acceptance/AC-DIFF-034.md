# AC-DIFF-034

Covers: R-DIFF-021
Kind: generated-test

```gherkin
Given a BaseDialect, and catalog table core.t with the columns id (integer, not nullable, identity True, default None, default_printed "nextval('core.t_id_seq'::regclass)"), n (integer, identity True, default None, default_printed None) and total (decimal(10,2), meta.physical_type "DECIMAL(10,2)", nullable, default None, meta.generated "(id * 2)", description "")
And desired columns id (integer, not nullable, default "nextval('core.t_id_seq'::regclass)" with default_sql true), n (integer, identity True) and total (integer, not nullable, default "0", description "Total")
When diff is called
Then the only change is alter_column_comment for total, and warnings is exactly ["core.t.total is a generated column in the database ((id * 2)); the plan doesn't change it"]
When the desired id has the raw default "nextval('core.other'::regclass)"
Then there is also one alter_column_default for id with detail {"from": "nextval('core.t_id_seq'::regclass)", "to": "nextval('core.other'::regclass)", "sql": true}, and no warning about identity
When the desired id has identity True and no default
Then id has no change and no warning
When the desired id has neither identity nor a default
Then warnings contains "cannot change identity of core.t.id" (R-DIFF-005's warning for a matched column whose identity differs)
```
