# R-DCORE-013

**R-DCORE-013** — `capabilities` MUST be a class attribute of `BaseDialect` and of each dialect class, read through the instance; `BaseDialect.__init__` MUST NOT assign `self.capabilities` or otherwise shadow it on the instance, so a subclass may override it with its own class attribute or with a property (as test dialects with one capability changed do), and the property's value is what every method of the dialect and of `resolve_enforcement` callers sees.
