# R-SRV-006

**R-SRV-006** — Files with extensions other than `.html` and `.json` MUST be served with the type `mimetypes.guess_type` gives (e.g. `text/css` for `.css`, `text/javascript` or `application/javascript` for `.js`), or `application/octet-stream` when it gives none. A query string or fragment in the request path MUST be ignored when resolving the file.
