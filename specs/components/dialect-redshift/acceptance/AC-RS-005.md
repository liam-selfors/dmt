# AC-RS-005

Covers: R-RS-005
Kind: generated-test

```gherkin
Given dialect() and recorded rows: tables [core/orders/null], columns [core/orders/id 1 "bigint" NO "\"identity\"(1, 0, ...)" null YES; core/orders/note 2 "character varying(20)" YES null "a note" NO], key_constraints [core/orders/pk_orders PRIMARY KEY id 1]
When introspection_queries(["core"]) is called and build_catalog is called on the rows
Then the queries reference information_schema.referential_constraints and pg_description; the catalog node table.core.orders has id bigint identity True, note string(20) described "a note", and primary key pk_orders [id]
```
