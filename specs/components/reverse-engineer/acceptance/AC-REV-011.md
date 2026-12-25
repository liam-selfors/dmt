# AC-REV-011

Covers: R-REV-010
Kind: generated-test

```gherkin
Given a catalog with table core.t (columns id, label) whose indexes are ix_g on [label] with postgres {"method": "gin", "opclass": ["ext.gin_trgm_ops"]}, ix_o on [label] with postgres {"method": "btree", "opclass": ["text_pattern_ops"]} and ix_p on [id] with postgres None, and platform {"postgres": {"extensions": [{"name": "plpgsql", "schema": "pg_catalog"}, {"name": "pg_trgm", "schema": "ext"}], "opclasses": []}}
When to_model_files and installed_extensions run on it
Then the model's ix_g has postgres {method: gin, opclass: [ext.gin_trgm_ops]}, ix_o has postgres {opclass: [text_pattern_ops]}, ix_p has no postgres key, and installed_extensions returns ["extension pg_trgm is installed in schema ext; add it to dmt_project.yml under postgres: extensions if the model needs it"]
```
