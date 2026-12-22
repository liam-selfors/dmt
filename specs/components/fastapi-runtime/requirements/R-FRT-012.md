# R-FRT-012

**R-FRT-012** — `load_function("<module>:<name>", route_name)` MUST import the module and return the attribute, and MUST raise `ConfigurationError` naming the route and the import path when the module can't be imported (with the reason, and the original exception as its cause), when it has no such attribute, when that is not callable, and when it is a coroutine function or an async generator function.
