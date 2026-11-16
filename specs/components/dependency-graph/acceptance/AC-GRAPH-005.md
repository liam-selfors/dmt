# AC-GRAPH-005

Covers: R-GRAPH-005
Kind: generated-test

```gherkin
Given a chain e1 references e2 references e3 references e4, and e0 references e1
When neighborhood is called with [e2] and (up=1, down=0), (up=None, down=0), (up=0, down=None), (up=0, down=0), and with ["entity.s.zz"]
Then the results are [e2, e3], [e2, e3, e4], [e0, e1, e2], [e2], and a GraphError
```
