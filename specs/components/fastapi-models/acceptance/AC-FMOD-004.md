# AC-FMOD-004

Covers: R-FMOD-004
Kind: generated-test

```gherkin
Given an Api with a list endpoint list_thing with the path param thing_code of a lookup column code string(3) and the filters id (bigint) and class (boolean), and a bound endpoint buy with the query fields side (string(4), accepted "fan" and "soup") and size (integer, accepted 1 and 2)
When pydantic TypeAdapters are made of the attributes of list_thing_params and buy_params
Then thing_code accepts "much longer" and refuses "a\x00"; id_ (python_name of the filter id, a builtin) accepts "12" and refuses "9223372036854775808" and "x"; class_ gives True for "true"; side accepts "fan" and refuses "other"; and size gives 2 for "2" and refuses "3"
```
