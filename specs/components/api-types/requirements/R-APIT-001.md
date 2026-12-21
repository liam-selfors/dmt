# R-APIT-001

**R-APIT-001** — `api_to_dict` MUST return a dict of plain JSON types whose keys, key order and nesting are exactly those of `interface/data/` (`Api.md` and its siblings), sharing no list or dict with `api`, and `api_from_dict(api_to_dict(a))` MUST equal `a` for every `Api` `a`, with every nested `Endpoint`, `Lookup`, `Shape` and `Field` rebuilt as its dataclass.
