# AC-SEL-002

Covers: R-SEL-002
Kind: generated-test

```gherkin
Given entities in package shop: customer (tags [Finance], schema core, subject_area sales, file models/sales/customer.yml) and dim_date (package dims, file models/date.yml), source table erp.regions
When select is called with each of ["tag:finance"], ["path:models/sales"], ["path:models/sal"], ["package:dims"], ["schema:co*"], ["subject_area:sales"], ["source:erp"], ["source:erp.reg*"], ["resource_type:source"], ["shop.cust*"], ["*date*"]
Then the results are [customer], [customer], [], [dim_date], [customer], [customer], [regions], [regions], [regions], [customer], [dim_date] (as unique ids)
```
