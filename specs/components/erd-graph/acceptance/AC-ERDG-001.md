# AC-ERDG-001

Covers: R-ERDG-001
Kind: generated-test

```gherkin
Given a manifest with source erp.regions (primary key region_id), entities customer (id pk, email unique, region_id references source erp.regions, subject_area "crm") and orders (id pk, customer_id references customer, subject_area "sales") in schema core
When build_graph is called
Then there are 3 nodes and 2 edges sorted by id; orders.customer_id has fk true; customer.email unique true; customer.id pk true; subject_areas is ["crm", "sales"] and schemas ["core", "erp"]
```
