# AC-EXEC-003

Covers: R-EXEC-003
Kind: generated-test

```gherkin
Given a DuckDB connection where a lock row for "shop/dev" from another invocation, holder "ops@host", acquired one hour ago, exists
When apply is called; then with break_lock True
Then the first raises LockHeld with holder "ops@host" and leaves exactly the other row; the second succeeds and afterwards no lock row remains
```
