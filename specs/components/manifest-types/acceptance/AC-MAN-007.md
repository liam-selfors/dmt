# AC-MAN-007

Covers: R-MAN-007
Kind: generated-test

```gherkin
Given Column(name="c", type="bigint"), ForeignKey(name="f", columns=["a"], ref_unique_id="entity.p.x", referenced_columns=["id"]) and Index(name="i", columns=["a"]), and a node whose description is "Größe ✓"
When their fields are read, the node is written twice with write_manifest to <tmp>/existing/manifest.json (the directory created beforehand), and node_checksum is computed
Then nullable is True, identity False, optional False, cardinality "many_to_one", on_delete "no_action", enforcement "auto", unique False; the file contains the bytes of "Größe ✓" literally and no "\\u"; the checksum equals "sha256:" + the hex SHA-256 of json.dumps(<node dict from manifest_to_dict, with original_file_path removed>, sort_keys=True, separators=(",", ":"), ensure_ascii=False) encoded as UTF-8;
  and read_manifest on <tmp>/nope.json and on a file holding "{" raise ManifestFormatError whose message contains that path
```
