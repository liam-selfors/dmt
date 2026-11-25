# AC-DOCT-007

Covers: R-DOCT-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer (customer_id bigint not null primary key pk_customer, email string) and orders (order_id bigint not null primary key pk_orders, customer_id bigint not null, foreign key fk_orders_customer to ref('customer')), main(["erd", "export", "--project-dir", dir, "--format", "mermaid"]) already run once
When the loaded erd_exporters module in sys.modules has export monkeypatched to return "PATCHED\n" and main runs again; and then, with erd_exporters removed from sys.modules, main runs with repo_root a temp dir holding only gen/erd-exporters/erd_exporters/__init__.py ("from .impl import export") and impl.py (export(graph, fmt, **kw) returns "PKG %d\n" % len(graph["nodes"]))
Then the first prints "PATCHED" and the second prints "PKG 2"
```
