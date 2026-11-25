# AC-DIFF-015

Covers: R-DIFF-007
Kind: generated-test

```gherkin
Given a dialect with constraint_names false, desired entity dim_date with check "quarter IN (1, 2, 3, 4)" (mode native) and check "label <> 'say \"hi\"'" (mode native)
And a catalog whose dim_date holds check "dim_date_quarter_check" with expression "(\"quarter\" IN (1, 2, 3, 4))" and check "dim_date_label_check" with expression "(label <> 'say hi')"
When diff is called
Then the quarter check gives no change, while the label check gives add_constraint for the desired check and drop_constraint "dim_date_label_check", because double quotes inside a string literal are kept
```
