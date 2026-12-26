# R-DIFF-021

**R-DIFF-021** — Two kinds of matched catalog column are not compared by R-DIFF-004 and R-DIFF-005 alone (D21):

- One with `meta.generated` MUST produce no `alter_column_type`, `alter_column_nullable` or `alter_column_default`, whatever the desired column says, and the warning `<relation key>.<column> is a generated column in the database (<meta.generated>); the plan doesn't change it`. Its comment is compared as for any other column.
- One whose `identity` is true and whose `default_printed` is not `None` (a PostgreSQL `serial` column), when the desired column has no `identity` but a raw default (`default_sql` true), MUST be compared by R-DIFF-005's rule for raw defaults, `default_printed` being the catalog text, with no identity warning. So a model that spells out `{sql: "nextval('shop.t_id_seq'::regclass)"}` still plans no change.
