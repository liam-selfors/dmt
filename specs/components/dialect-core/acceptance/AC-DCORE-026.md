# AC-DCORE-026

Covers: R-DCORE-018
Kind: generated-test

```gherkin
Given catalog rows for table core.t with indexes ix_g (method gin, opclass "gin_trgm_ops", one column label), ix_b (method btree, opclass null, column id) and ix_n (no method or opclass keys), extensions rows [{name: pg_trgm, schema: ext}] opclasses rows [{name: gin_trgm_ops, schema: ext, method: gin, is_visible: false}] and schemas rows [{schema_name: core}, {schema_name: ext}, {schema_name: "Empty One"}]
When BaseDialect().build_catalog(rows) runs
Then ix_g's postgres is {"method": "gin", "opclass": ["gin_trgm_ops"]}, ix_b's and ix_n's are None, and the catalog's platform is {"postgres": {"extensions": [{"name": "pg_trgm", "schema": "ext"}], "opclasses": [{"name": "gin_trgm_ops", "schema": "ext", "method": "gin", "is_visible": false}], "schemas": ["core", "ext", "Empty One"]}}
And rows with only schemas rows [{schema_name: core}] give platform {"postgres": {"extensions": [], "opclasses": [], "schemas": ["core"]}}, rows without extensions, opclasses or schemas give platform None, and BaseDialect().create_index of a node and ix_g renders the plain CREATE INDEX of the protocol
```
