# AC-BQ-003

Covers: R-BQ-003
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding core.customer (id bigint) and node core.orders (id bigint not null described "Key", customer_id bigint, created_at timestamp_tz; primary key pk_orders [id]; foreign key fk_orders_customer [customer_id] -> core.customer [id]; description "Orders"; physical {"bigquery": {"partition_by": {"field": "created_at"}, "cluster_by": ["customer_id"], "require_partition_filter": true}}), modes informational
When create_table is called
Then it returns exactly one statement: "CREATE TABLE core.orders (\n  id INT64 NOT NULL OPTIONS(description='Key'),\n  customer_id INT64,\n  created_at TIMESTAMP,\n  PRIMARY KEY (id) NOT ENFORCED,\n  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED\n) PARTITION BY TIMESTAMP_TRUNC(created_at, DAY) CLUSTER BY customer_id OPTIONS(description='Orders', require_partition_filter=TRUE)"
```
