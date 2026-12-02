# R-FIX-005

**R-FIX-005** — Each row MUST be inserted with one `connection.execute(sql, params)` where `sql` is `INSERT INTO <dialect.relation(node)> (<columns>) VALUES (<placeholders>)`, the columns being the row's keys in order through `dialect.quote_identifier` joined with `, `, the placeholders one `?` per column joined with `, `, and `params` the row's values in the same order, unchanged. Rows run in `inserts` order, one statement per row, so the first rejected row stops the fixture.
