# AC-DIFF-033

Covers: R-DIFF-020
Kind: generated-test

The dialect is BaseDialect and every constraint has mode native.

```gherkin
Given catalog table core.product with the columns id (integer), ip (type "INET", meta.physical_type "INET"), and old (integer), the primary key pk_p on [id], the unique key uq_ip on [ip], the check ck_ip "ip > 1", the check ck_old "old > 1", the foreign key fk_far [old] with ref_unique_id "table.auth.users" to [id], the index ix_old on [old], and meta.unmodelled listing, each with reason "r", the column ip, the unique uq_ip, the foreign_key fk_far, the check ck_ip and the index ix_expr
And a desired core.product with only the column id and the primary key pk_p on [id]
When diff is called with previous None
Then the changes are exactly drop_column old, drop_constraint ck_old and drop_index ix_old
And unmanaged is exactly ["check ck_ip on core.product", "column ip on core.product", "foreign_key fk_far on core.product", "index ix_expr on core.product", "unique uq_ip on core.product"], and there are no warnings
When diff is called with a previous whose core.product (the same unique_id) also has the column IP and the index ix_expr on [id]
Then there are also a drop_column for ip and a drop_index for ix_expr, and neither is in unmanaged
When the desired table also has the index IX_EXPR on [id] and diff is called with previous None
Then no change concerns ix_expr, unmanaged has no entry for it, and warnings is exactly ["index IX_EXPR on core.product exists, but r; the plan leaves it as it is"]
When the desired table instead also has the column ip integer
Then there is an alter_column_type for ip, destructive with change incompatible since INET is not a logical type (R-DIFF-004), and unmanaged has no entry for the column
```
