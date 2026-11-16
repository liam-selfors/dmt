# AC-CFG-006

Covers: R-CFG-006
Kind: generated-test

```gherkin
Given dmt-logging configured in json format to a buffer, a minimal project "shop", and in its directory a profiles.yml whose profile shop has a prod target (type postgres, schema core) with password "pw-Secret-77" and token "tok-Secret-88"
When load_target selects prod and then dmt-logging log("info", "e", "pw-Secret-77 tok-Secret-88") is called
Then the logged line contains neither secret
```
