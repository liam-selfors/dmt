# AC-COMP-035

Covers: R-COMP-025
Kind: generated-test

```gherkin
Given the model-compiler module
When check_problem is called with "(email ~ '^a'::text)", ["id", "Email"], "postgres"; with "email = 'a'", ["id"], "postgres"; with "id > (((", ["id"], "postgres"; and with "id > 1", ["ID"]
Then it returns None, "it names email, which isn't a column of the model", "it doesn't parse as SQL" and None
When default_problem is called with "'it''s'", "-1.5", "CURRENT_DATE", "gen_random_uuid()" and "'a'::text"
Then it returns None for the first three and "it isn't a literal, current_timestamp or current_date" for the last two
When default_problem is called with raw True and "gen_random_uuid()", "('a\b'::text || 'c'::text)" (one backslash), "now(); drop table t", "(1 +" followed by a line break and "1)", and ""
Then it returns None, "it can't be scanned", "; outside a string literal", "it spans more than one line" and "it is empty"
```
