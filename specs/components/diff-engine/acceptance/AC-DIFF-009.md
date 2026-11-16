# AC-DIFF-009

Covers: R-DIFF-009
Kind: generated-test

```gherkin
Given a dialect with indexes true, desired indexes ix_a [a] and ix_b [b], and catalog indexes IX_A [a], ix_b [c] and ix_z [z]; and the same with indexes false
When diff is called
Then the first gives add_index ix_b, drop_index ix_b, drop_index ix_z and nothing for ix_a; the second gives no index changes
```
