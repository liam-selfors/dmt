# AC-BQ-009

Covers: R-BQ-003
Kind: generated-test

`d` is `dialect()`. Throughout, `\` is one backslash character and `<NL>` one newline. Node `o` is `orders` in schema `core` with description `it's` and physical options `{"labels": {"k\"": "v"}}`; grant `g` is privilege `select` to `["user:a\"b@x.com"]`.

```gherkin
Given d
When string_literal is called on it's, a\b and a<NL>b
Then it returns 'it\'s', 'a\\b' and 'a\nb' (each a backslash escape, no newline character in the result)
And comment_table(o) is ["ALTER TABLE core.orders SET OPTIONS (description='it\'s')"]
And table_options(o) contains labels=[("k\"", "v")]
And grant(o, g) is ['GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "user:a\"b@x.com"']
And every statement above parses with sqlglot read="bigquery"
```
