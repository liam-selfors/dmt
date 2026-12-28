# AC-DCORE-029

Covers: R-DCORE-020
Kind: generated-test

```gherkin
Given rows for table shop.p with the columns a, b, c (each integer), n ("numeric(10,2)") and g (integer, generated "(a * 2)"), the primary key pk_p on [a, b], the unique key uq_c on [c], the unique key uq_g on [g] and the unique key uq_n on [n]
And table shop.t with the columns id, x, y (each integer), label ("varchar") and ip ("inet"), the primary key pk_t on [id, ip], and foreign keys fk_ok [x, y] -> shop.p [a, b], fk_c [x] -> shop.p [c], fk_order [y, x] -> shop.p [b, a], fk_g [x] -> shop.p [g], fk_n [x] -> shop.p [n], fk_far [x] -> auth.users [id] and fk_ip [ip] -> shop.p [c]
And checks rows on shop.t ck_x (columns ["x"]), ck_ip (columns ["x", "ip"]), "ck-dash" (columns ["x"]) and ck_old (no key columns)
And indexes rows on shop.t: ix_x on x; ix_lower with the two rows x (ordinal 1) and column_name null (ordinal 2); ix_part on x with unmodelled "an expression or partial index can't be modelled yet"; ix_gone on "lower(label" (not a column); ix_ip on ip; ix_why on x with unmodelled "an exclusion constraint can't be modelled yet"
When BaseDialect().build_catalog(rows) runs
Then shop.p's meta.unmodelled is, in order, the column g ("a generated column can't be modelled yet") and the unique uq_g ("it uses the column g, which can't be modelled")
And shop.t's lists, in order: column ip ("type inet can't be modelled yet"); primary_key pk_t ("it uses the column ip, which can't be modelled"); foreign_key fk_order ("shop.p has no primary or unique key on (b, a)"), fk_g ("shop.p has no primary or unique key on (g)"), fk_n ("type integer can't reference type decimal(10,2)"), fk_far ("the table it references, auth.users, isn't in the imported schemas or can't be modelled") and fk_ip ("it uses the column ip, which can't be modelled"); check ck_ip ("it uses the column ip, which can't be modelled") and ck-dash ("its name can't be used in a model"); index ix_lower, ix_part and ix_gone (each "an expression or partial index can't be modelled yet"), ix_ip ("it uses the column ip, which can't be modelled") and ix_why ("an exclusion constraint can't be modelled yet")
And shop.t's indexes are exactly [ix_x], while its primary key, seven foreign keys and four checks are all still on the node
```
