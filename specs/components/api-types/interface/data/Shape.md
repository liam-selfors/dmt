# `Shape` and `Field`

A named object of a request or a response.

```json
{"name": "Order", "fields": ["a Field"]}
```

`Field`:

```json
{"name": "side", "type": "string(4)", "shape": null, "list": false,
 "nullable": false, "required": true, "accepted_values": ["fan", "soup"],
 "min": null, "max": null}
```

Exactly one of `type` (a logical type's canonical text) and `shape` (a
shape name) is set. `list` means a list of them. Required: the two
`name`s. Defaults: `fields` `[]`, `list` and `nullable` false, `required`
true, the rest `null`.
