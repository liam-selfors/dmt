# AC-DBTX-002

Covers: R-DBTX-002
Kind: generated-test

```gherkin
Given the same manifest plus entity core.line with primary key [order_id, line_no]
When export is called, and with dbt_utils False
Then orders.customer_id has data_tests ["not_null", {"relationships": {"arguments": {"to": "source('core', 'customer')", "field": "id"}}}], orders.status has an accepted_values test with values ["new", "paid"], line has a table-level dbt_utils.unique_combination_of_columns test over [order_id, line_no]; without dbt_utils line has no table tests
```
