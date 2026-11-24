# AC-BQ-013

Covers: R-BQ-004
Kind: generated-test

`d` is `dialect()`.

```gherkin
Given d
When validate_physical is called on each partition_expiration_days value
Then validate_physical({"partition_expiration_days": true}) and validate_physical({"partition_expiration_days": 0}) each give one message starting "partition_expiration_days must be", while validate_physical({"partition_expiration_days": 7}) gives []
```
