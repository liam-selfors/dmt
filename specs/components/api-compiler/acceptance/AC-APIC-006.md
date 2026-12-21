# AC-APIC-006

Covers: R-APIC-006
Kind: generated-test

```gherkin
Given the shop manifest and the section {"current_user": {"entity": "ref('app_user')"}, "routes": [{"name": "buy", "method": "post", "path": "/buy", "handler": "m:f", "guard": "m:g"}]}
When compile_api is called
Then user is {"entity": "entity.shop.app_user", "key": "user_id"} and the endpoint has access "signed_in" and guard "m:g"
And without current_user it is E406 at "/api/routes/0" containing "buy"; with access "public" and the guard, E406 at "/api/routes/0/guard"; and with current_user naming price, E406 at "/api/current_user/entity"
And a product resource without access, with the operation list, and no current_user is E406 at "/api/resources/0/operations/list" containing "list_product"
```
