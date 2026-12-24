# AC-DCORE-021

Covers: R-DCORE-013
Kind: generated-test

```gherkin
Given a subclass Nv of BaseDialect with a read-only property capabilities that returns dataclasses.replace(BaseDialect.capabilities, not_valid=True), and a subclass Nf whose class attribute capabilities is dataclasses.replace(BaseDialect.capabilities, fk_actions=False)
When Nv() and Nf() are constructed
Then construction raises nothing, Nv().capabilities.not_valid is true, Nf().capabilities.fk_actions is false, and "capabilities" is not in vars(Nv()) or vars(Nf())
```
