# AC-PLAN-046

Covers: R-PLAN-003
Kind: generated-test

```gherkin
Given BaseDialect, every mode native, and a catalog holding core.b (id integer, primary key pk_b [id]) and core.a (id integer, x integer, primary key pk_a [id], check aaa_check "x > 0", and foreign key zz_fk [x] to core.b [id])
When plan is called with a manifest that has core.a without the check and the foreign key, and core.b unchanged
Then the drop_constraint steps are, in this order, the one for zz_fk and then the one for aaa_check
Given Nv, a BaseDialect subclass whose capabilities equal the base's except not_valid true, a catalog holding core.b (id integer, x integer, primary key pk_b [id]) and core.a (id integer, x integer, primary key pk_a [id]), and a manifest with defaults constraint_validation "deferred" that gives core.b the check ck_b_x "x > 0" and core.a the foreign key fk_a_x [x] to core.b [id]
When plan is called
Then the last two steps are, in this order, "validate check ck_b_x on core.b" and "validate foreign_key fk_a_x on core.a", following their add_constraint steps (checks before foreign keys) rather than the names of their tables
```
