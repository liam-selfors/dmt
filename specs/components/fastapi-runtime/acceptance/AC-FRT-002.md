# AC-FRT-002

Covers: R-FRT-002
Kind: generated-test

```gherkin
Given each database, the runtime and write routes whose work inserts an order and then returns a value
When run is called with returns TypeAdapter(dict[str, int]), status 201 and the value {"n": 1}; the same with {"n": "x"}; no returns and None; and no returns and {"n": 1}
Then the answers are 201 with the JSON {"n": 1} and content type application/json, 500 internal_error, 204 with an empty body, and 500 internal_error; and each 500 left no order behind
```
