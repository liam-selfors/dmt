# AC-COMP-018

Covers: R-COMP-018
Kind: generated-test

```gherkin
Given source erp (schema erp_raw, database lake) with table regions (columns region_id int, name varchar(50); primary_key [region_id])
When compile_documents runs
Then the manifest has node source.shop.erp.regions with resource_type source, source_name erp, schema erp_raw, database lake,
  column types integer and string(50), and primary key pk_regions [region_id]
```
