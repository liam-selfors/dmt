# AC-CTASK-009

Covers: R-CTASK-009
Kind: generated-test

```gherkin
Given a minimal project "shop" with packages.yml listing a local minimal project "dims", and an existing target/ directory, and no profiles.yml anywhere (HOME pointed at an empty temp dir, DMT_PROFILES_DIR unset)
When main(["deps", ...]), main(["clean", ...]) and main(["schema"]) run
Then deps and clean each return 0, deps prints "Installed dims (local)", clean removes target/ and dmt_packages/ and prints both, and schema prints JSON whose $id is "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"
```
