# R-MAN-001

**R-MAN-001** — `manifest_to_dict` MUST produce a dict of plain JSON types (dict, list, str, int, float, bool, None) whose keys and nesting are exactly those of `interface/data/Manifest.md` and the node documents it references, and `manifest_from_dict(manifest_to_dict(m))` MUST equal `m` for every manifest `m`, with every nested constraint rebuilt as its dataclass.
