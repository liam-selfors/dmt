# AC-DTASK-005

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given that applied project after the column customer.email is deleted from its model file
When main(["apply", "--project-dir", dir]) runs, then with "--allow-destructive"
Then the first returns 2, stderr names the destructive step, and the column still exists; the second returns 0 and the column is gone
```
