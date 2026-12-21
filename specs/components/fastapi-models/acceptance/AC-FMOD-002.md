# AC-FMOD-002

Covers: R-FMOD-002
Kind: generated-test

```gherkin
Given a shape All with a field for each of string(3), smallint, bigint, decimal(4,0), decimal(4,2), float64, boolean, date, time, timestamp, timestamp_tz, uuid and json, all not required, and a shape Lim with side string accepted "fan" or "soup" and n integer min 1 max 9
When JSON text is validated and written back with model_dump_json(by_alias=True, exclude_unset=True)
Then "abc", 32767, 9223372036854775807, 9999, "12.30", 1.5, true, "2026-01-02", "10:00:00", "2026-01-02T10:00:00", "2026-01-02T10:00:00-05:00", a uuid and {"a": [1]} come back equal, the decimal(4,2) as the string "12.30" and the timestamp_tz as "2026-01-02T15:00:00Z"
And refused are "abcd", a string with a NUL, 32768, 9223372036854775808, 10000, "123.45", "1.234", NaN for the float, a timestamp with an offset and a timestamp_tz without one, side "zebra" with no "zebra" in the error's msg, and n 0 and 10
And Lim's JSON schema has enum ["fan", "soup"] for side
```
