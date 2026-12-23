# AC-CFG-010

Covers: R-CFG-003
Kind: generated-test

```gherkin
Given environment variable SHOP_SCHEMA "analytics" set and a project with vars {"region": "eu"}
When render_text is called on "{{ 7 * 7 }} {{ env_var(\"SHOP_SCHEMA\") | upper }} {{ var(\"region\") }} {% for c in [\"a\", \"b\"] %}{{ c }}{% endfor %}"
Then it returns "49 ANALYTICS eu ab"
And render_text on "{{ lipsum }}", on "{{ range(3) | list }}", on "{{ var.__name__ }}" and on "{% set x = [] %}{{ x.append(1) }}" each raises ConfigError with path source_name
```
