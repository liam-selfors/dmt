# AC-REV-014

Covers: R-REV-012
Kind: generated-test

```gherkin
Given a catalog with table shop.t whose columns have these default / default_printed pairs:
  a "'new'" / "'new'::shop.order_status"
  b "current_timestamp" / "now()"
  c "current_timestamp" / "(now())::date"
  d "'now'" / "('now'::text)::date"
  e "gen_random_uuid()" / "gen_random_uuid()"
  f "'abc'" / "'abc'::character varying(2)"
  g "nextval('shop.shared'::regclass)" / "nextval('shop.shared'::regclass)"
  h "-1.5" / "'-1.5'::numeric"
  i "ARRAY['a'::text, 'b'::text]" / "ARRAY['a'::text, 'b'::text]"
  j (the same text as default) / a line break, "CASE", a line break, "    WHEN (now() > 'x  y'::text) THEN 1", a line break, "    ELSE 2", a line break, "END"
  k "'a::b'" / "'a::b'::text"
  l "'x'" / None
  m "upper('x')" / None
  n None / None
When to_model_files is called
Then the columns' defaults are a "'new'", b "current_timestamp", c {"sql": "(now())::date"}, d {"sql": "('now'::text)::date"}, e {"sql": "gen_random_uuid()"}, f {"sql": "'abc'::character varying(2)"}, g {"sql": "nextval('shop.shared'::regclass)"}, h "-1.5", i {"sql": "ARRAY['a'::text, 'b'::text]"}, j {"sql": "CASE WHEN (now() > 'x  y'::text) THEN 1 ELSE 2 END"}, k "'a::b'", l "'x'", m {"sql": "upper('x')"}, and n has no default key
Given a catalog with the integer column id (identity True, default None, default_printed "nextval('shop.t_id_seq'::regclass)") and the string column code (identity True, default None)
When to_model_files is called
Then id has "identity": true and no default key, and code has neither
```
