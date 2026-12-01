# AC-DTASK-009

Covers: R-DTASK-003
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and entities customer (`customer_id` bigint primary key), orders (`order_id` bigint primary key, `customer_id` bigint referencing ref('customer')) and audit_log (`audit_id` bigint primary key), applied once with main(["apply", ...])
When a nullable column `note` of type string is added to each of the three entities and main(["plan", "--project-dir", dir, "-s", "audit_log"]) runs
Then it returns 0, target/plan.json has at least one step, and every step whose phase is not create_schema has unique_id entity.shop.audit_log, among them one that adds the column note
```
