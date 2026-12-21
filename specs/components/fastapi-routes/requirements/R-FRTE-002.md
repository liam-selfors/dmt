# R-FRTE-002

**R-FRTE-002** — `create_app` MUST import every handler and guard with `load_function`, passing the endpoint's name, so that a missing one raises `ConfigurationError` before any request, and MUST raise `ConfigurationError` naming an endpoint whose `access` is `signed_in` when `current_user` is `None`. Creating two apps from one package, with different arguments, MUST give two independent apps.
