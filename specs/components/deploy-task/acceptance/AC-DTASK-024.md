# AC-DTASK-024

Covers: R-DTASK-005
Kind: generated-test

The project: the README quick start's, a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (description "A customer who places orders."; `id` bigint primary key, `email` string not null) and entity `orders` (description "An order placed by a customer."; `id` bigint primary key, `customer_id` bigint not null referencing `ref('customer')`). Each entity's description makes its table render as a CREATE TABLE and a COMMENT ON TABLE statement.

```gherkin
Given that project
When main(["plan", "--project-dir", dir]) and then main(["apply", "--project-dir", dir]) run
Then plan prints "-- 3 additive, 0 safe, 0 destructive", the group lines "-- [1] additive: create schema main", "-- [2-3] additive: create table main.customer" and "-- [4-5] additive: create table main.orders", and "Plan: 3 to add, 0 safe, 0 destructive"
And apply returns 0 and its stdout has exactly these lines before the convergence line, in order: "[1] success create schema main", "[2-3] success create table main.customer", "[4-5] success create table main.orders", "Apply complete: 3 change(s)"
And "create table main.customer" appears on exactly one line of apply's stdout, and run_results.json still has 5 results, one per statement, with indexes 1 to 5
```
