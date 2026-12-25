# AC-DCORE-023

Covers: R-DCORE-015
Kind: generated-test

```gherkin
Given d = BaseDialect() bound to a manifest m, and q = d.with_stored_names({"Customer", "Email"})
When names are quoted
Then d.fold_identifier("Customer") is "Customer", type(q) is BaseDialect, q's bound manifest is m, q.quote_identifier("Customer") is "\"Customer\"", q.quote_identifier("customer") is "customer", q.quote_identifier("select") is "\"select\"", d.quote_identifier("Customer") is "Customer", and q.relation of a node with schema shop and name Customer is "shop.\"Customer\""
```
