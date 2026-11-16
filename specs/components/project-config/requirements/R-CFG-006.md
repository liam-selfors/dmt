# R-CFG-006

**R-CFG-006** — `load_target` MUST call `dmt-logging`'s `register_secret` with the string value of every credential key named `password`, `private_key`, `private_key_passphrase`, `token`, `client_secret` or `keyfile_json` (a non-string `keyfile_json` is registered as its `json.dumps`), before returning.
