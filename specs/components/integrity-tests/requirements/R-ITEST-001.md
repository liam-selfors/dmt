# R-ITEST-001

**R-ITEST-001** — `build_tests` MUST create one test per constraint in `modes[unique_id]` of every selected entity (all entities when `select` is `None`) whose mode is not `native`, or every constraint when `include_native` is true; plus, when `include_native` is true, one `not_null` test per non-nullable column. Kinds come from `dialect-core` `resolve_enforcement`'s `kinds` for the entity; accepted-value checks come from the dialect's `accepted_value_checks` method, so their string values use that dialect's `string_literal`.
