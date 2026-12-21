# AC-PLAN-029

Covers: R-PLAN-017
Kind: generated-test

The dialect is `dialect-core`'s `BaseDialect`. A step is compared as the tuple (phase, kind, classification, unique_id, relation_key, description).

```gherkin
Given an empty catalog and entities shop.a and shop.b (schema core, columns id integer and other_id integer, primary keys pk_a and pk_b on [id]), a with foreign key fk_a_b [other_id] to b [id] and b with foreign key fk_b_a [other_id] to a [id]
When plan is called
Then the first step is ("create_schema", "create_schema", "additive", None, "core", "create schema core"), the add_constraint phase holds exactly ("add_constraint", "add_constraint", "additive", "entity.shop.a", "core.a", "add foreign_key fk_a_b on core.a") and ("add_constraint", "add_constraint", "additive", "entity.shop.b", "core.b", "add foreign_key fk_b_a on core.b") in either order, all three have reasons [], and summary counts 5 additive
Given the same with every node's database "wh"
When plan is called
Then the first step's relation_key is "wh.core" and its description "create schema wh.core"
```
