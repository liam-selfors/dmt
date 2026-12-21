# AC-LAY-012

Covers: R-LAY-006
Kind: generated-test

```gherkin
Given a graph of 12 nodes n0 to n11, n<i> having i % 4 columns, with an edge from n<i> to n<j> for every i and j with j < i and (i * 7 + j * 5) % 3 = 0, and an edge from n5 to itself
When layout is called with LR and with TB, with column_mode all
Then no segment of any route passes through the inside of the rectangle of a node other than that edge's source and target, every route has only horizontal and vertical segments, no two consecutive points are equal, and every point is within 0 and width, and 0 and height
```
