# AC-DDL-003

Covers: R-DDL-003
Kind: generated-test

```gherkin
Given snowflake DDL "CREATE TABLE dw.core.t (id NUMBER(38,0), pid NUMBER(38,0), PRIMARY KEY (id), FOREIGN KEY (pid) REFERENCES dw.core.p (id), CHECK (id > 0));"
When import_ddl(text, "snowflake") is called
Then the node has primary key pk_t, foreign key fk_t_p with ref_unique_id table.dw.core.p, check ck_t_1, and column type bigint
```
