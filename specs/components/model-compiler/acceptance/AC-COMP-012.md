# AC-COMP-012

Covers: R-COMP-012
Kind: generated-test

```gherkin
Given customer.id bigint and foreign keys from columns typed integer, string and decimal(10,2), plus one to a source table with no columns using referenced_columns [region_id]
When compile_documents runs
Then the integer one is accepted, the string and decimal ones each give E210 naming both types, and the source one is accepted
```
