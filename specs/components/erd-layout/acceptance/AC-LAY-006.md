# AC-LAY-006

Covers: R-LAY-006
Kind: generated-test

```gherkin
Given the LR layout of a referencing b and a self-referencing node s
When the routes are inspected
Then the a->b route has 4 integer points starting on a left side x = a.x and ending at b.x + 240, the two middle points share x, and the s route has 4 points starting and ending at x = s.x + 240
```
