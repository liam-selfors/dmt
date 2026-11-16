# AC-DIFF-002

Covers: R-DIFF-002
Kind: generated-test

```gherkin
Given previous holding entity core.old_orders, a catalog with core.old_orders, core.legacy, core.dmt_audit and core.dmt_deploy_lock, and a manifest without old_orders
When diff is called
Then there is one drop_table (destructive) for core.old_orders, unmanaged is ["core.legacy"], and nothing mentions the audit tables
```
