# AC-COMP-004

Covers: R-COMP-004
Kind: generated-test

```gherkin
Given a domain "email" (type string(320), classification pii, checks ["{column} like '%@%'"]) and an entity "customer" with columns email (domain email) and backup_email (domain email, classification confidential), and a column with domain "nope"
When compile_documents runs
Then email has type "string(320)" and classification pii, backup_email keeps confidential, checks include ck_customer_email_1 with expression "email like '%@%'", and there is an E203 for "nope"
```
