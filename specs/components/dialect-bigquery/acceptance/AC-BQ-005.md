# AC-BQ-005

Covers: R-BQ-004
Kind: generated-test

```gherkin
Given a node with integer column k and date column d, and physical options {"partition_by": {"field": "k", "range": {"start": 0, "end": 100, "interval": 10}}, "labels": {"team": "fin"}}, {"partition_by": {"field": "d"}}, and invalid {"partition_by": {"field": "d", "granularity": "week"}, "cluster_by": ["a", "b", "c", "d", "e"], "colour": 1}
When create_table and validate_physical are called
Then the first renders " PARTITION BY RANGE_BUCKET(k, GENERATE_ARRAY(0, 100, 10))" and "labels=[(\"team\", \"fin\")]", the second " PARTITION BY d", and the invalid options give three messages naming granularity, cluster_by and colour
```
