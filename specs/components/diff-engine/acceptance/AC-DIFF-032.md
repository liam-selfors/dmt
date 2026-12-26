# AC-DIFF-032

Covers: R-DIFF-019
Kind: generated-test

The dialect is BaseDialect. Entity and catalog table are core.orders with the columns id (integer) and status, every check has mode native, and `previous` is None. The catalog's status has type "string", accepted_values ["new", "paid"] and meta {"physical_type": "CORE.ORDER_STATUS", "enum_type": "core.order_status"}, and the catalog has no checks.

```gherkin
Given desired status is string with accepted_values ["paid", "new"]
When diff is called
Then there are no changes and no warnings
Given instead accepted_values ["new", "paid", "refunded"]
When diff is called
Then the changes are exactly one alter_column_type for status, destructive, with detail {"from_type": "CORE.ORDER_STATUS", "to_type": "VARCHAR", "change": "incompatible"}, and one add_constraint for ck_orders_status_values, and warnings is exactly ["core.orders.status has the enum type core.order_status; the plan keeps it only while the model has type string and accepted_values with exactly its labels (new, paid). To keep the enum, change its labels in the database or the list in the model"]
And the same alter_column_type and warning come from accepted_values ["New", "paid"], from string with no accepted_values (then with no add_constraint), and from string(20) with accepted_values ["new", "paid"] (then with to_type "VARCHAR(20)")
Given accepted_values ["new", "paid"] and a catalog check ck_orders_status_values "status IN ('new', 'paid')"
When diff is called
Then there are no changes and no warnings
```
