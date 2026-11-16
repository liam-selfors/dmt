# AC-CTASK-009

Covers: R-CTASK-009
Kind: generated-test

```gherkin
Given a minimal project "shop" with packages.yml listing a local minimal project "dims", and an existing target/ directory
When main(["deps", ...]), main(["clean", ...]) and main(["schema"]) run
Then deps prints "Installed dims (local)", clean removes target/ and dmt_packages/ and prints both, and schema prints JSON whose $id is "https://dmt.dev/schemas/model-file/v1.json"
```
