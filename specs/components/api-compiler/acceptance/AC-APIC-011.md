# AC-APIC-011

Covers: R-APIC-011
Kind: generated-test

```gherkin
Given the shop manifest and a public product resource with the operations list, create {"columns": ["colour"]}, update {"columns": ["name"]} and delete, then one with owner "product_id", then one with access "owner"
When compile_api is called for each, with current_user app_user
Then the first gives exactly three E409, at the create, update and delete operations, with messages "create is not supported yet", "update is not supported yet" and "delete is not supported yet"
And the second gives an E409 at its owner with "owner is not supported yet", and the third one at its access with "access: owner is not supported yet"
```
