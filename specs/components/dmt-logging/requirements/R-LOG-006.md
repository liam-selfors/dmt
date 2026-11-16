# R-LOG-006

**R-LOG-006** — Independently of registered secrets, `log` MUST replace with `***` the value of any field whose name, compared case-insensitively, is `password`, `token`, `private_key`, `private_key_passphrase`, `client_secret`, `secret` or `keyfile_json`, and the value of any such key inside a dict field value at any depth.
