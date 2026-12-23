# AC-FMOD-006

Covers: R-FMOD-006
Kind: generated-test

```gherkin
Given a manifest with the entities product and orders, both in schema "Core", orders with the foreign keys "FK_Orders_Product" to product and one with a 70-character name to product, and an Api with missing {<product's id>: "unknown_product", <orders' id>: "no_order"}
When tables_source's text for the dialect without quoting is imported
Then REFERENCES is {("core", "orders", "fk_orders_product"): "unknown_product", ("core", "orders", <the first 63 characters of the long name, lower case>): "unknown_product"}
And with quoting True the first key is ("Core", "orders", "FK_Orders_Product")
```
