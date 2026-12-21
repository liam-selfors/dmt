# AC-DIFF-021

Covers: R-DIFF-001 R-DIFF-011
Kind: generated-test

```gherkin
Given an entity orders with renamed_from was_orders whose physical options for the dialect differ from those it has in previous, and a catalog holding was_orders and no orders
When diff is called
Then the changes are exactly one rename_table with detail {"from": "was_orders", "to": "orders"} followed by one rebuild_table with reason "physical options changed"
And unmanaged is empty
```
