# `ErdGraph`

```json
{"nodes": [{"id": "entity.shop.orders", "name": "orders", "schema": "core",
            "database": null, "package": "shop", "resource_type": "entity",
            "relation_key": "core.orders", "subject_area": "sales", "tags": [],
            "owner": null, "description": "",
            "columns": [{"name": "id", "type": "bigint", "nullable": false,
                         "pk": true, "fk": false, "unique": false,
                         "description": "", "classification": null}],
            "change": null, "dbt": {"sources": [], "models": []}}],
 "edges": [{"id": "entity.shop.orders|fk_orders_customer",
            "source": "entity.shop.orders", "target": "entity.shop.customer",
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "referenced_columns": ["id"], "cardinality": "many_to_one",
            "optional": false, "mode": null, "change": null}],
 "subject_areas": ["sales"], "schemas": ["core"], "packages": ["shop"]}
```

Nodes are sorted by id, edges by id. `change` is `null`, `added`,
`changed` or `dropped`; `mode` the enforcement mode from the plan or
`null`.
