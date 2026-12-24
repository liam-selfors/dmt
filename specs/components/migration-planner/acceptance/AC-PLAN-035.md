# AC-PLAN-035

Covers: R-PLAN-018
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass named "postgres" whose fold_identifier lower-cases, with quoting off, and a catalog with tables shop."Customer" (columns id bigint primary key and "Email" string) and shop.customer_note (column id bigint primary key)
And a manifest with entity Customer in schema shop (columns id bigint primary key, Email string, and a new column Phone string), entity customer_note unchanged, and a new entity Order_Line (id bigint primary key, customer_id bigint with a native foreign key to Customer's id)
When plan is called
Then the plan adds column Phone to shop."Customer" with SQL containing "shop.\"Customer\"" and "ADD COLUMN Phone" (Phone unquoted), creates table shop.Order_Line whose foreign key references shop."Customer" ("id" or id), has no step on column Email or on customer_note, and the caller's manifest is unchanged
And with a catalog that also holds shop."CUSTOMER", plan with a model entity named CUSTOMER plans against shop."CUSTOMER", and with a model entity named customer raises PlanError naming "Customer" and "CUSTOMER"
```
