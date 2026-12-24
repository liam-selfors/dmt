# AC-DCORE-023

Covers: R-DCORE-015
Kind: generated-test

```gherkin
Given d = BaseDialect() bound to a manifest m
When q = d.quoted() is taken
Then d.fold_identifier("Customer") is "Customer", type(q) is BaseDialect, q.quoting is true, d.quoting is false, q.quote_identifier("customer") is "\"customer\"" while d.quote_identifier("customer") is "customer", and q's bound manifest is m
```
