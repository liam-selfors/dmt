# R-FRT-013

**R-FRT-013** — When the middleware that `install` adds reads a request body itself (a body without `Content-Length`), an `http.disconnect` message that arrives before the message with `more_body` false MUST end the request: the app is not called, so no route, guard or handler runs and nothing is committed, and nothing is sent to the client. A body that has arrived only in part is never passed on as complete (#54). A request whose body arrives whole behaves as R-FRT-010 says.
