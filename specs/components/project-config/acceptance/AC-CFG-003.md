# AC-CFG-003

Covers: R-CFG-003
Kind: generated-test

```gherkin
Given environment variable SHOP_SCHEMA "analytics" set, DOES_NOT_EXIST unset, a project with vars {"region": "eu"} and cli_vars {"region": "us"}
When render_text is called on "{{ env_var(\"SHOP_SCHEMA\") }}-{{ var(\"region\") }}-{{ var(\"tier\", \"gold\") }}",
  on "{{ env_var(\"DOES_NOT_EXIST\") }}", on "{{ var(\"nope\") }}", and on "{{ target.password }}" with a target whose credentials have password "pw"
Then the first returns "analytics-us-gold", the second raises ConfigError mentioning DOES_NOT_EXIST,
  the third raises ConfigError mentioning nope, and the fourth raises ConfigError
```
