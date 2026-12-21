# AC-PLAN-025

Covers: R-PLAN-003
Kind: generated-test

The dialect is a BaseDialect subclass named "lake" whose drop_constraint method raises UnsupportedOperation("drop_constraint is not supported on lake"). The catalog holds core.alpha (columns id integer and zeta_id integer, check ck_alpha "id > 0") and core.zeta (column id integer, primary key pk_zeta [id], check ck_zeta "id > 0"), neither with a foreign key.

```gherkin
Given a manifest with entities shop.alpha and shop.zeta (schema core, the same columns, zeta with that primary key, no checks), and alpha with a foreign key fk_alpha_zeta [zeta_id] to entity.shop.zeta [id]
When plan is called
Then every rebuild_table step of entity.shop.zeta comes before the first rebuild_table step of entity.shop.alpha, and both entities have such steps
```
