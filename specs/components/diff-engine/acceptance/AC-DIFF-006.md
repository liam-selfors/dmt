# AC-DIFF-006

Covers: R-DIFF-006
Kind: generated-test

```gherkin
Given desired orders with primary key pk_orders [id] (native), unique key uq_orders_ref [ref] (informational), foreign key fk_orders_customer [customer_id] -> core.customer [id] (native) and the catalog holding PK "orders_id_pkey" [ID], unique "orders_ref_key" [ref] and a foreign key "x_fk" [customer_id] -> core.customer [id]
When diff is called
Then there are no constraint changes; and when the catalog foreign key instead references core.client, there is an add_constraint for fk_orders_customer with mode native and a drop_constraint with name x_fk
```
