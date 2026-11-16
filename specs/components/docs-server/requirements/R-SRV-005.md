# R-SRV-005

**R-SRV-005** — Every response MUST carry `Cache-Control: no-store` and a `Content-Length` header: the file size for a 200 (also on `HEAD`, which MUST send no bytes after the header block), and `0` with an empty body for 404 and 405. A 405 MUST carry `Allow: GET, HEAD`; a 404 MUST NOT carry `Allow`.
