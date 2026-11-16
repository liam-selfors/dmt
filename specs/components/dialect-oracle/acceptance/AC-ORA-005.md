# AC-ORA-005

Covers: R-ORA-004
Kind: generated-test

```gherkin
Given node core.t (id bigint) with physical {"oracle": {"tablespace": "users", "compress": true, "pctfree": 10}} and options {"pctfree": 100, "colour": 1}
When create_table and validate_physical are called
Then the statement ends with ") PCTFREE 10 COMPRESS TABLESPACE users" and validate_physical returns two messages naming pctfree and colour
```
