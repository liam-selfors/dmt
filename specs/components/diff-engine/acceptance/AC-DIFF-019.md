# AC-DIFF-019

Covers: R-DIFF-011
Kind: generated-test

```gherkin
Given a dialect named snowflake and an entity core.t whose catalog table matches it exactly
When diff is called with desired physical {"snowflake": {}} and previous physical {}, then with the two swapped, then with desired physical {"snowflake": null} and previous physical {"snowflake": {}}
Then each has no change
Given desired physical {"snowflake": {"cluster_by": ["b"]}}, previous physical {"snowflake": {"cluster_by": ["a"]}}, a dialect whose capabilities have indexes and comments true, a desired index ix_new the catalog lacks, a catalog index ix_old the entity lacks, a desired table description and column description the catalog lacks, and a desired grant of select to bi that previous lacks
When diff is called
Then the changes for core.t are exactly one rebuild_table and one grant
```
