# AC-DUCK-015

Covers: R-DUCK-014
Kind: generated-test

```gherkin
Given an in-memory DuckDB holding the type mood AS ENUM ('ok', 'it''s fine', 'Sad'), the sequence tick, the table main.g with the columns id INTEGER and twice INTEGER GENERATED ALWAYS AS (id * 2), the table main.t with the columns id INTEGER, state mood, date DATE, started DATE DEFAULT CAST('2020-01-01' AS DATE), note VARCHAR DEFAULT 'id' and code VARCHAR DEFAULT nextval('tick'), the check id > 0 on t, the indexes ix_note on t (note) and ix_lower on t (lower(note)), and the view v selecting id from t
When introspection_queries(["main"]) run and build_catalog is called
Then main.g's column twice has default None and a meta.generated containing "id", and main.g's meta.unmodelled is exactly the column twice ("a generated column can't be modelled yet")
And main.t's state has type "string" and accepted_values ["ok", "it's fine", "Sad"]
And started and note have no meta key generated, started has default "'2020-01-01'" and note has default "'id'"
And code has identity False and a default_printed starting "nextval("
And main.t's meta.unmodelled is exactly the index ix_lower ("an expression or partial index can't be modelled yet"), its indexes are exactly [ix_note], it has one check, and the platform is {"views": [{"schema": "main", "name": "v", "kind": "view"}]}
```
