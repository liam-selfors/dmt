# AC-DBX-008

Covers: R-DBX-003
Kind: generated-test

`d` is `dialect()`. Throughout, `\` is one backslash character and `<NL>` one newline. Node `o` is `orders` in schema `core` with description `it's` and a column `note string` with description `a\b`.

```gherkin
Given d
When string_literal is called on it's, a\b and a<NL>b
Then it returns 'it\'s', 'a\\b' and 'a\nb' (each a backslash escape, no newline character in the result)
And comment_column(o, note) is ["ALTER TABLE core.orders ALTER COLUMN note COMMENT 'a\\b'"]
And column_definition(note) ends with " COMMENT 'a\\b'" and table_options(o) contains " COMMENT 'it\'s'"
And every statement above, and the create_table of o, parses with sqlglot read="databricks"
```
