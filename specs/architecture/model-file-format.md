---
id: arch-model-file-format
title: Model File Format (version 1)
status: draft
owners: [dmt-core]
---

# Model File Format (version 1)

## Purpose

Records the governance of the model file format, the user-authored
contract of dmt. The format itself is defined normatively, once, in
`specs/components/model-schema/interface/data/` (`ModelFile.md` and its
siblings), so that every component that reads or writes model files
receives it as part of `model-schema`'s interface.

## Governance

Any change to those documents is a change to every user project. It
MUST be backward compatible within format version 1 (new optional keys
only), or introduce format version 2 with a migration path.

## Change log

- Initial draft; normative content moved into `model-schema`'s interface.
