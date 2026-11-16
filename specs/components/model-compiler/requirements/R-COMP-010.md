# R-COMP-010

**R-COMP-010** — Every foreign key `references` MUST resolve per `model-schema`'s `ModelFile.md` "Ref expressions": `ref(name)` in the same package, `ref(pkg, name)` in package `pkg`, `source(s, t)` to a source table of the same package. An unresolvable ref, or one whose quotes are not a matching pair, MUST be `E206` with the ref text in the message; a ref to an entity with `enabled: false` MUST be `E207`.
