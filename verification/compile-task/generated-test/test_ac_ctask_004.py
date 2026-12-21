# hotdocs-criterion: sha256:4136a780dabedf4d3f1ae2145de33e91ef8ecceb4e5731c2351b5bcd0d173c94
"""AC-CTASK-004: print_diagnostics writes errors (in given order), then
warnings, then the summary line "<e> error(s), <w> warning(s)"."""

import io
from dataclasses import dataclass

import compile_task


@dataclass(frozen=True)
class Diagnostic:
    """Stand-in mirroring model-compiler's documented Diagnostic shape."""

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


def test_print_diagnostics_orders_errors_then_warnings_then_summary():
    w1 = Diagnostic(
        severity="warning", code="W1", message="first warning",
        path="a.yml", line=3, node=None,
    )
    e2 = Diagnostic(
        severity="error", code="E2", message="second error",
        path="b.yml", line=1, node=None,
    )
    e1 = Diagnostic(
        severity="error", code="E1", message="first error",
        path="a.yml", line=2, node=None,
    )
    diagnostics = [w1, e2, e1]

    buf = io.StringIO()
    result = compile_task.print_diagnostics(diagnostics, buf)
    assert result is None

    lines = buf.getvalue().splitlines()
    assert lines == [
        "b.yml:1: error E2: second error",
        "a.yml:2: error E1: first error",
        "a.yml:3: warning W1: first warning",
        "2 error(s), 1 warning(s)",
    ]
    # Each diagnostic line is exactly its str()
    assert lines[0] == str(e2)
    assert lines[1] == str(e1)
    assert lines[2] == str(w1)