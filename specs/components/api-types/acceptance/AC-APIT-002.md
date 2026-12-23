# AC-APIT-002

Covers: R-APIT-002
Kind: generated-test

```gherkin
Given the dict {"title": "t", "later": 1, "endpoints": [{"name": "n", "kind": "bound", "method": "get", "path": "/n", "later": 2}], "shapes": [{"name": "S", "fields": [{"name": "f", "type": "date"}]}]}
When api_from_dict is called
Then the Api has user None, max_body_bytes 1048576 and missing {}, the endpoint has access "signed_in", status 200, page_size 50, refusals {}, lookups [] and lock None, and the field has required True, nullable False and list False
And without the endpoint's path it raises ApiFormatError whose message contains "path" and "Endpoint"; without title, one containing "title" and "Api"; with kind "create", one containing "create"; and for a list instead of a dict, an ApiFormatError
```
