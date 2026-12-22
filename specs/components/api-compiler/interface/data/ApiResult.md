# `ApiResult` and `ApiIssue`

`ApiResult` is a dataclass, fields in this order:

```json
{"api": "an api-types Api, or null", "issues": ["an ApiIssue"]}
```

`api` is `null` exactly when there are issues.

`ApiIssue` is a frozen dataclass, fields in this order:

```json
{"code": "E402", "message": "app_user has no column colour",
 "pointer": "/api/resources/0/columns/2"}
```

`pointer` is an RFC 6901 JSON Pointer from the root of the model file, so
it starts with `/api`.

| Code | Reported for |
| --- | --- |
| `E401` | a reference to no entity |
| `E402` | a column that its entity does not have |
| `E403` | a shape that is not declared, or that contains itself |
| `E404` | a type or a name that the API cannot use |
| `E405` | two routes, names or parameters that collide |
| `E406` | a user or guard that cannot be checked |
| `E407` | a key or path that does not name one row |
| `E408` | a use that would reveal a column that is not returned |
| `E409` | a feature that is not built yet |
