# AC-APIT-001

Covers: R-APIT-001
Kind: generated-test

```gherkin
Given an Api with a user, missing for two entities, two shapes (one with a field that is a list of the other) and three endpoints: a list with a lookup, a parent, filters and a descending sort; a get whose lookup has two columns; and a bound one with a guard, lock, body, a query field, a response and two refusals
When api_from_dict(json.loads(json.dumps(api_to_dict(a)))) is called
Then the result equals a, its endpoints are Endpoint instances, their lookups Lookup instances, its shapes Shape instances and their fields and the query Field instances
And list(api_to_dict(a)) is ["title", "user", "max_body_bytes", "missing", "shapes", "endpoints"], each endpoint dict's keys are in the order of Endpoint.md, and appending to an endpoint's lists in the dict leaves a unchanged
```
