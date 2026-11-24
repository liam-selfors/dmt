# AC-DDL-005

Covers: R-DDL-003
Kind: generated-test

```gherkin
Given postgres DDL "CREATE TABLE s.t (id INT, a INT, b INT, UNIQUE (a, b), CHECK (a > 0), CHECK (b > 0)); ALTER TABLE s.t ADD PRIMARY KEY (id); CREATE UNIQUE INDEX ix_t_b ON s.t (b); COMMENT ON COLUMN s.t.a IS 'First';"
When import_ddl(text, "postgres") is called
Then table.s.t has primary key pk_t [id] with id nullable false, unique key uq_t_a_b [a, b], checks ck_t_1 and ck_t_2 in that order, a unique index ix_t_b [b], and column a described "First" while id and b have description ""
And there are no warnings
```
