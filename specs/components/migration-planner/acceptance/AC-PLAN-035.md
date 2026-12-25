# AC-PLAN-035

Covers: R-PLAN-018
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass named "postgres" whose fold_identifier lower-cases, with quoting off, and a catalog with tables shop."Customer" (columns id bigint primary key and "Email" string) and shop.customer_note (column id bigint primary key)
And a manifest with entity Customer in schema shop (columns id bigint primary key, Email string, and a new column Phone string), entity customer_note unchanged, and a new entity Order_Line (id bigint primary key, customer_id bigint with a native foreign key to Customer's id)
When plan is called
Then the plan adds column Phone to shop."Customer" with SQL containing "shop.\"Customer\"" and "ADD COLUMN Phone" (Phone unquoted), creates table shop.Order_Line whose foreign key references shop."Customer" ("id" or id), has no step on column Email or on customer_note, and the caller's manifest is unchanged
And with a catalog that also holds tables shop.Legacy and shop.legacy (built by Pg().build_catalog, so they carry case_clash), the plan has the same steps and its unmanaged lists "shop.Legacy" and "shop.legacy"; and with a model that also declares an entity legacy, plan raises PlanError naming both
And with a catalog whose shop."Customer" also has a column "EMAIL" string, a model that also declares EMAIL string has no step on either column, and a model whose column is named email instead of Email (and has no EMAIL) raises PlanError naming "Email" and "EMAIL"
```
