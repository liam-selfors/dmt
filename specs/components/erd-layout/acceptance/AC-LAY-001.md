# AC-LAY-001

Covers: R-LAY-001
Kind: generated-test

```gherkin
Given a node with columns id (pk), customer_id (fk), note, flag (unique)
When node_size is called with all, keys and none
Then the results are (240, 108), (240, 90) and (240, 36)
```
