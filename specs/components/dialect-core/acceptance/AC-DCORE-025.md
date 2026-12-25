# AC-DCORE-025

Covers: R-DCORE-017
Kind: generated-test

```gherkin
Given Pg, a BaseDialect subclass whose fold_identifier lower-cases, and catalog rows with tables shop.Orders and shop.orders (each with a column id) and shop."Customer" (column id)
When Pg().build_catalog(rows) runs
Then it returns three table nodes, with unique ids "table.shop.Orders", "table.shop.orders" and "table.shop.customer", the first two having meta case_clash ['shop."Orders"', 'shop.orders'] and the third no case_clash
And align_names with a manifest whose only entity is shop.Customer returns without error
And align_names with a manifest holding entity shop.orders raises ValueError whose message is 'tables shop."Orders", shop.orders differ only in case; dmt can\'t manage them', as it does for an entity shop.order_line with renamed_from orders, and for an entity whose foreign key targets an entity shop.ORDERS
```
