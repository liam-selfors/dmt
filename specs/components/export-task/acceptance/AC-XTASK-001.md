# AC-XTASK-001

Covers: R-XTASK-001
Kind: generated-test

```gherkin
Given the project
When main is called with ["export", "fastapi"] without --out, with an unknown flag, with ["export"], with ["export", "flask"], with --out my-api, with --out class, and with ["export", "fastapi", "-h"]
Then the first six return 3 with usage or the name at fault on stderr and write nothing, and the last returns 0 with every help text of the CLI document on stdout, whitespace collapsed
```
