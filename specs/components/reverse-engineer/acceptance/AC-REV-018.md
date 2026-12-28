# AC-REV-018

Covers: R-REV-001
Kind: generated-test

Each line below is compared with a line of the file's text after removing the spaces it starts with.

```gherkin
Given a catalog with table core.t whose string columns have these default / default_printed pairs: a "'new'" / "'new'::text", b "'it''s'" / "'it''s'::text", c "current_timestamp" / "('now'::text)::date", d `'say "hi"'` / `'say "hi"'::text`, and e "'x'" / None
When to_model_files is called
Then the text of core/t.yml has the lines `default: "'new'"`, `default: "'it''s'"`, `sql: "('now'::text)::date"` and `default: "'x'"`, and no line of it contains three single quotes in a row
And the text loads with yaml.safe_load to columns whose defaults are a "'new'", b "'it''s'", c {"sql": "('now'::text)::date"}, d `'say "hi"'` and e "'x'", as R-REV-012 gives them
```
