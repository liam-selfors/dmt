# Jinja rendering context

`dmt_project.yml`, `profiles.yml` and every model file are rendered as
Jinja text before YAML parsing. The context provides exactly:
`env_var(name, default=None)` (raises a config error naming the variable
when unset and no default is given), `var(name, default=None)` (project
`vars`, then `--vars` overrides), and `target` (the selected target's
keys, excluding every key named `password`, `private_key`,
`private_key_passphrase`, `token`, `client_secret` or `keyfile_json`; not
available while rendering `profiles.yml` itself). Nothing else is
defined: rendering is sandboxed, so Jinja's default globals such as
`range` are not available, and templates cannot reach Python internals.
