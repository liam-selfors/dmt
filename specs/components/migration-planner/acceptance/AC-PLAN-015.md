# AC-PLAN-015

Covers: R-PLAN-011
Kind: generated-test

```gherkin
Given steps 1 additive create_schema (unique_id null) described "create schema main", steps 2 and 3 additive create_table of entity.shop.customer both described "create table main.customer", step 4 additive create_table of entity.shop.orders described "create table main.orders", and step 5 a dict with the keys of a PlanStep, additive create_table of entity.shop.orders described "create table main.orders"
When group_steps is called with them
Then it returns three groups: first 1, last 1, label "[1]", description "create schema main" with one step; first 2, last 3, label "[2-3]", kind create_table, classification additive, unique_id entity.shop.customer with steps 2 and 3; first 4, last 5, label "[4-5]", description "create table main.orders" with steps 4 and 5
And group_steps([]) returns []

Given steps 1 and 2 both additive add_column of entity.shop.t described "x", except that step 2 is classified safe
When group_steps is called with them
Then it returns two groups labelled "[1]" and "[2]"

Given a manifest for project shop on duckdb with two entities, customer and orders, in schema main, each with an entity description (so each is rendered as a CREATE TABLE and a COMMENT ON TABLE statement), and an empty catalog
When plan is called
Then summary is {"additive": 3, "safe": 0, "destructive": 0} and render_sql's second line is "-- 3 additive, 0 safe, 0 destructive", matching its three group lines "-- [1] additive: create schema main", "-- [2-3] additive: create table main.customer" and "-- [4-5] additive: create table main.orders"
```
