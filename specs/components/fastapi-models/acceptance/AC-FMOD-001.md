# AC-FMOD-001

Covers: R-FMOD-001
Kind: generated-test

```gherkin
Given an Api with the shapes Order (lines: a list of Line; note: string, nullable, not required; class: integer, not required; json: string; first: Line) and Line (n: integer), in that order
When models_source's text is imported and Order validates {"lines": [{"n": 1}], "json": "x", "first": {"n": 2}}
Then model_dump(by_alias=True, exclude_unset=True) gives that dict back, and python_name("class"), ("json"), ("json_"), ("list"), ("model_id"), ("Order") and ("note") are "class_", "json_", "json__", "list_", "model_id_", "Order_" and "note"
And validation refuses the dict with an extra key, without json, with "class": null, and with lines null, and accepts it with "note": null
And the text for Api(title="x") with an empty manifest imports, and calling models_source twice gives equal text
```
