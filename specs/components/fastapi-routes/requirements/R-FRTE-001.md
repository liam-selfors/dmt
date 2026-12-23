# R-FRTE-001

**R-FRTE-001** — `create_app` MUST return an app with the API's `title`, one route for each endpoint in the order of `api.endpoints`, whose method, path, name and operation id are the endpoint's, and `install` applied with `max_body_bytes`; its Runtime MUST have the generated `TABLES` and `REFERENCES`, the API's `user`, and the arguments given. With `docs` false the app MUST serve no OpenAPI document and no documentation page; with `docs` true, `/openapi.json` MUST name every endpoint's body, query, answer and success status, and the status and codes of its refusals.
