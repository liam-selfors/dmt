# hotdocs-criterion: sha256:e6a52f6e24c9e640ad7d627a7dd737b193adf1e97eca36482c99710e193b7fe1
import io
from dataclasses import dataclass

import compile_task


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: str = None
    line: int = None
    node: str = None

    def __str__(self):
        return (
            str(self.path) + ":" + str(self.line) + ": "
            + self.severity + " " + self.code + ": " + self.message
        )


def test_print_diagnostics_errors_then_warnings_then_summary():
    w1 = Diagnostic(severity="warning", code="W1", message="first warning",
                    path="a.yml", line=3, node=None)
    e2 = Diagnostic(severity="error", code="E2", message="second error",
                    path="b.yml", line=1, node=None)
    e1 = Diagnostic(severity="error", code="E1", message="first error",
                    path="a.yml", line=2, node=None)
    diagnostics = [w1, e2, e1]

    buf = io.StringIO()
    compile_task.print_diagnostics(diagnostics, buf)

    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip() != ""]
    assert lines == [
        str(e2),
        str(e1),
        str(w1),
        "2 error(s), 1 warning(s)",
    ]
    assert lines[0] == "b.yml:1: error E2: second error"
    assert lines[1] == "a.yml:2: error E1: first error"
    assert lines[2] == "a.yml:3: warning W1: first warning"