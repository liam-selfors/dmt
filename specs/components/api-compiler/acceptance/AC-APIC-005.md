# AC-APIC-005

Covers: R-APIC-005
Kind: generated-test

```gherkin
Given the shop manifest and a public app_user resource with the operations list and get, tried with, one at a time: filters ["email"]; key "email"; key "email" and columns ["handle", "email"]; columns ["handle"] and sort ["is_admin"]; columns ["handle"] alone
And a public bound get route with path "/by-mail/{app_user.email}", first with no resources, then with a resource of app_user whose columns are ["handle", "email"]
When compile_api is called for each
Then the first gives E408 at the filter and the second E408 at "/api/resources/0/key", both containing "email"; the third none; the fourth E408 at the sort item, containing "is_admin"; the fifth none, though its lists sort by user_id
And the route gives E408 at "/api/routes/0/path" without the resource and none with it
```
