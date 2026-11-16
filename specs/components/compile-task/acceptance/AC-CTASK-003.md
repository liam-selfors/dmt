# AC-CTASK-003

Covers: R-CTASK-003
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and an entity with physical {"duckdb": {"cluster_by": ["id"]}}, and a project with defaults strict_constraints true whose entity has a check (duckdb resolves checks natively) and a foreign key (duckdb resolves it to test)
When compile_context is called on each
Then the first is not ok with an E301 diagnostic mentioning cluster_by; the second is not ok with an E302 diagnostic mentioning strict_constraints
```
