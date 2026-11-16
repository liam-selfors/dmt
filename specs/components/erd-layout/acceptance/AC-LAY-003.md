# AC-LAY-003

Covers: R-LAY-003
Kind: generated-test

```gherkin
Given layer 0 nodes p1 and p2 and layer 1 nodes ca (references p2) and cb (references p1), so that id order alone would put ca above cb
When layout is called with LR
Then p1 is above p2, and cb is above ca (the edges do not cross)
```
