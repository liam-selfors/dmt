# AC-LINT-004

Covers: R-LINT-004
Kind: generated-test

```gherkin
Given entity "Order" with primary key [id] and description, columns id bigint, select bigint, customer_id integer (foreign key to customer.id bigint, no index), phone_number string classified pii, home_address string; and config {"rules": {"require-owner": "error", "naming-convention": {"case": "snake"}}}
When lint is called
Then findings include naming-convention for entity Order, no-reserved-words for entity Order and column select, fk-type-match for column customer_id, an entity-level fk-index finding (column None) whose message names fk_order_customer,
  pii-classification for home_address but not phone_number, and require-owner (error); and with {"rules": {"fk-index": "off", "pii-classification": {"patterns": ["select"]}}} there is no fk-index finding and a pii-classification finding for select
```
