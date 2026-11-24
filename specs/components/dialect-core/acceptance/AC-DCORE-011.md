# AC-DCORE-011

Covers: R-DCORE-005
Kind: generated-test

`d` is `BaseDialect()` bound to a manifest holding `core.customer` (id bigint) and `core.orders` (customer_id bigint). Foreign key `fk` is `fk_o_c` [customer_id] → `core.customer` [id] with on_delete `set_null` and on_update `cascade`; `fk0` is the same with both actions `no_action`.

```gherkin
Given Capabilities() with no arguments
When its fields are read
Then every field equals the Capabilities data document's JSON, including dialect "ansi", fk_actions, transactional_ddl, indexes, identity, comments, grants, rename_column, rename_table, alter_type, constraint_names and drop_constraint all true, index_blocks_alter false, and max_identifier_length 63; and d.capabilities equals Capabilities()

Given d
When constraint_body("foreign_key", fk) is called with mode "native", then with mode "informational", and constraint_body("foreign_key", fk0)
Then the first is "FOREIGN KEY (customer_id) REFERENCES core.customer (id) ON DELETE SET NULL ON UPDATE CASCADE" and the other two are "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"

Given a subclass of BaseDialect whose capabilities set fk_actions false
When constraint_body("foreign_key", fk) is called with mode "native"
Then it is "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"

Given node core.orders with description "" and column amount described "", then with column amount described "Net"
When comment_column is called
Then the first returns [] and the second ["COMMENT ON COLUMN core.orders.amount IS 'Net'"]

Given a node whose foreign key is fk_b requested native, and Capabilities with modes.foreign_key ["informational"]
When resolve_enforcement(node, caps) is called without strict
Then errors has exactly one message (strict defaults to false, so no strict_constraints message)
```
