# AC-BQ-012

Covers: R-BQ-003
Kind: generated-test

`d` is `dialect()`. Node `o` is `orders` in schema `core` with column `id integer` nullable false and primary key `pk_orders` [`id`].

```gherkin
Given d
When create_schema and add_constraint are called
Then create_schema("core") is ["CREATE SCHEMA IF NOT EXISTS core"] and create_schema("core", "my-proj") is ["CREATE SCHEMA IF NOT EXISTS `my-proj`.core"]
And add_constraint(o, "primary_key", the primary key, "informational") is ["ALTER TABLE core.orders ADD PRIMARY KEY (id) NOT ENFORCED"]
```
