# AC-REV-012

Covers: R-REV-011
Kind: generated-test

The texts are what PostgreSQL 16 prints for the check that dmt writes for the values on the right.

```gherkin
Given a catalog with table shop.a whose columns are vn string(5), v string, tx string, cn char(3), i integer, bi bigint, num decimal(5,2), f8 float64, b boolean, b1 boolean, "Status" string, "order" string, q string, one string(5), onei integer, onen integer, each with one check named ck_a_<column>_values, whose expressions are, in that order:
  "((vn)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"
  "((v)::text = ANY ((ARRAY['b'::character varying, 'a'::character varying])::text[]))"
  "(tx = ANY (ARRAY['a'::text, 'b'::text]))"
  "(cn = ANY (ARRAY['a'::bpchar, 'b'::bpchar]))"
  "(i = ANY (ARRAY[1, 2, '-3'::integer]))"
  "(bi = ANY (ARRAY[(1)::bigint, (2)::bigint, '3000000000'::bigint]))"
  "(num = ANY (ARRAY[1.5, (2)::numeric, ('-3'::integer)::numeric]))"
  "(f8 = ANY (ARRAY[(1.5)::double precision, (2)::double precision]))"
  "(b = ANY (ARRAY[true, false]))"
  "(b1 = true)"
  "((\"Status\")::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"
  "(\"order\" = ANY (ARRAY['a'::text, 'b'::text]))"
  "(q = ANY (ARRAY['it''s'::text, 'a,b'::text, 'c)::text'::text, 'e\"f'::text, 'NULL'::text, '1'::text, ''::text]))"
  "((one)::text = 'a'::text)"
  "(onei = 1)"
  "(onen = '-1'::integer)"
When to_model_files is called
Then the entity has no checks key, and the columns' accepted_values are, in that order, ["a", "b"], ["b", "a"], ["a", "b"], ["a", "b"], [1, 2, -3], [1, 2, 3000000000], [1.5, 2, -3], [1.5, 2], [true, false], [true], ["a", "b"], ["a", "b"], ["it's", "a,b", "c)::text", "e\"f", "NULL", "1", ""], ["a"], [1] and [-1]
```
