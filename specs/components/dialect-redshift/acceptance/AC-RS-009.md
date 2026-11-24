# AC-RS-009

Covers: R-RS-004
Kind: generated-test

```gherkin
Given dialect()
When validate_physical is called with {"sortkey": []}, {"sortkey": "d"}, {"sortkey": ["d", 1]} and {"sortkey": ["d"]}
Then the first three each give exactly one message starting "sortkey must be", and the last gives []
```
