# AC-PLAN-017

Covers: R-PLAN-003
Kind: generated-test

The catalog has `core.orders` (columns `id`, `amount`, `customer_id`; indexes `ix_amt` [`amount`] and `ix_gone` [`customer_id`]). The manifest's `orders` keeps the same columns and has indexes `ix_amt` [`amount`, `customer_id`] and `ix_cust` [`customer_id`]; `ix_gone` is no longer declared.

```gherkin
Given BaseDialect and that catalog and manifest
When plan is called with allow_destructive true
Then the orders steps are, in order: drop_index ix_amt (drop_constraint phase), create_index ix_amt on [amount, customer_id] and create_index ix_cust (index phase), drop_index ix_gone (drop phase); ix_amt is dropped exactly once and created exactly once, and its drop step comes before its create step
```
