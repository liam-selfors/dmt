# AC-FRTE-002

Covers: R-FRTE-002
Kind: generated-test

```gherkin
Given the shop package with a signed_in bound route buy with the handler "rules:buy" and the guard "rules:may_buy"
When create_app is called with both present; with the module lacking buy; with it lacking may_buy; and without current_user
Then the first returns an app, and the others raise the package's runtime.ConfigurationError naming "buy", the second and third also the import path
And two apps made with settings "a" and "b" on two database files each give their handlers their own settings and rows
```
