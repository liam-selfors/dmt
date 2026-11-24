# AC-DCORE-014

Covers: R-DCORE-003
Kind: generated-test

`Angle` is a subclass of `BaseDialect` whose only override is `string_literal(v)` returning `"<" + v + ">"`. Node `o` is `orders` in schema `core` with description `Orders` and a column `status string` with accepted_values `["new", "it's"]`.

```gherkin
Given BaseDialect() and Angle()
When string_literal("it's"), comment_table(o) and accepted_value_checks(o) are called on each
Then BaseDialect gives "'it''s'", ["COMMENT ON TABLE core.orders IS 'Orders'"] and one check ck_orders_status_values "status IN ('new', 'it''s')"
And Angle gives "<it's>", ["COMMENT ON TABLE core.orders IS <Orders>"] and one check ck_orders_status_values "status IN (<new>, <it's>)"
And the module function accepted_value_checks(o, literal=Angle().string_literal) gives the same check as Angle
```
