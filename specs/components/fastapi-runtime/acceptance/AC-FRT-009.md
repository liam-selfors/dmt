# AC-FRT-009

Covers: R-FRT-009
Kind: generated-test

```gherkin
Given a FastAPI app with install, a runtime whose current_user is a dependency that reads the X-User header as an int or None, and two post endpoints taking the int query parameter n, one depending on signed_in and one on anyone, that return the dependency's value
When they are requested without the header and with n "x", and with X-User 0 and n 1
Then signed_in gives 401 {"error": "not_signed_in"} and then 0; anyone gives 422 and then 0
And with a runtime without current_user, anyone with n 1 gives null
```
