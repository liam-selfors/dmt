# AC-GRAPH-004

Covers: R-GRAPH-004
Kind: generated-test

```gherkin
Given the same manifest, where x has foreign keys fk_x_y (to y) and fk_x_z (to z), y has fk_y_x (to x) and v has fk_v_v (to v)
When cyclic_foreign_keys is called
Then it returns [("entity.s.x", "fk_x_y"), ("entity.s.y", "fk_y_x")]
```
