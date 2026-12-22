# `models.py`

For each shape, a class with the shape's name. For each `list` and `get`
endpoint, a class `<endpoint name>_row` with its `columns`. For each
endpoint, a class `<endpoint name>_params` that is a plain namespace: one
attribute `python_name(<param>)` for each path param, filter and `query`
field, whose value is the type of that parameter for a FastAPI signature.

A class's fields are attributes `python_name(<field>)` with the field's
name as alias, and it refuses unknown keys.

| Logical type | Python type | JSON |
| --- | --- | --- |
| `string`, `char` | `str` without a NUL character | string |
| `smallint`, `integer`, `bigint` | `int` within the type's range | number |
| `decimal` of scale 0 | `int` of at most its precision's digits | number |
| other `decimal` | `Decimal` of its precision and scale | string |
| `float32`, `float64` | `float`, finite | number |
| `boolean` | `bool` | boolean |
| `date`, `time` | `date`, `time` | ISO 8601 string |
| `timestamp` | `datetime` without an offset | ISO 8601 string |
| `timestamp_tz` | `datetime` with an offset, converted to UTC | ISO 8601 string |
| `uuid` | `UUID` | string |
| `json` | any JSON value | as is |
