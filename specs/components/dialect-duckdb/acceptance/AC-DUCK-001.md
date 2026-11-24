# AC-DUCK-001

Covers: R-DUCK-001
Kind: generated-test

```gherkin
Given dialect()
When resolve_enforcement from dialect-core is called on a node with primary key pk_t, foreign key fk_t_p (auto) and check ck_t_1 (auto) using its capabilities
Then modes are pk_t native, fk_t_p test, ck_t_1 native; and add_constraint for a foreign key and drop_constraint raise UnsupportedOperation; and every other capabilities field equals the dialect-core base value except those R-DUCK-001 lists (in particular inline all true, alter_add check false, transactional_ddl true, indexes true, identity true, comments true, rename_column true, rename_table true, alter_type true, grants false, constraint_names false, drop_constraint false, index_blocks_alter true, max_identifier_length 255)
```
