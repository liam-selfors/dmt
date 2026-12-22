# R-APIT-002

**R-APIT-002** — `api_from_dict` MUST give a key that is absent its documented default, ignore an unknown key of an `Api`, `Endpoint`, `Lookup`, `Shape` or `Field`, so newer minor additions stay readable, and raise `ApiFormatError` naming the key and the object's class when a required field is absent, and naming the value when an endpoint's `kind` is not `list`, `get` or `bound`. A `d` that is not a dict is an `ApiFormatError` too. `title` is required on an `Api`.
