# AC-COMP-010

Covers: R-COMP-010
Kind: generated-test

```gherkin
Given a minimal project "shop", a minimal project "dims" installed at dmt_packages/dims/ declaring entity "date_dim" (primary key [date_id] bigint) in dmt_packages/dims/models/d.yml, the root project declaring source erp with table regions, and foreign keys referencing ref("dims", "date_dim"), source("erp", "regions"), ref("ghost") and an entity whose target has enabled false
When compile_project runs
Then the first two resolve to entity.dims.date_dim and source.shop.erp.regions, ref("ghost") gives E206 mentioning ghost, and the disabled target gives E207
```
