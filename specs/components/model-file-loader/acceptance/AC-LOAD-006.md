# AC-LOAD-006

Covers: R-LOAD-006
Kind: generated-test

```gherkin
Given a RawDocument with positions {"": 1, "/entities": 2, "/entities/0": 3}
When line_of is called with "/entities/0/columns/5", "/entities" and "/nothing"
Then the results are 3, 2 and 1
```
