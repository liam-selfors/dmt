"""Model linter: checks a compiled manifest against modelling standards."""

import re
from dataclasses import dataclass
from typing import Optional

__all__ = ["lint", "rules", "LintConfigError", "LintFinding"]


class LintConfigError(ValueError):
    """Raised for an invalid lint configuration."""


@dataclass(frozen=True)
class LintFinding:
    rule: str
    severity: str
    node: str
    column: Optional[str]
    message: str


_RULES = [
    ("require-primary-key", "error"),
    ("require-description", "warn"),
    ("naming-convention", "warn"),
    ("no-reserved-words", "error"),
    ("pii-classification", "warn"),
    ("fk-type-match", "warn"),
    ("fk-index", "warn"),
    ("max-columns", "warn"),
    ("require-owner", "off"),
]

_DEFAULT_SEVERITY = dict(_RULES)

_SEVERITIES = ("off", "warn", "error")

_CASES = {
    "snake": re.compile(r"^[a-z][a-z0-9_]*$"),
    "upper_snake": re.compile(r"^[A-Z][A-Z0-9_]*$"),
    "camel": re.compile(r"^[a-z][a-zA-Z0-9]*$"),
    "pascal": re.compile(r"^[A-Z][a-zA-Z0-9]*$"),
    "any": None,
}

_DEFAULT_PII_PATTERNS = [
    "email", "phone", "ssn", "social_security", "birth", "dob", "address",
    "first_name", "last_name", "full_name", "passport", "tax_id",
    "national_id", "ip_address",
]

_RESERVED = frozenset([
    "all", "alter", "and", "as", "asc", "between", "by", "case", "check",
    "column", "comment", "connect", "constraint", "create", "current_date",
    "current_timestamp", "current_user", "default", "delete", "desc",
    "distinct", "drop", "else", "end", "false", "foreign", "from", "grant",
    "group", "having", "in", "index", "insert", "into", "is", "join", "key",
    "level", "like", "limit", "not", "null", "offset", "on", "or", "order",
    "partition", "primary", "range", "references", "rownum", "rows",
    "select", "session_user", "start", "sysdate", "table", "then", "to",
    "true", "union", "unique", "update", "user", "values", "when", "where",
    "window", "with",
])

_PII_OK = ("pii", "restricted", "confidential")


def _check_columns(v):
    return isinstance(v, bool)


def _check_case(v):
    return isinstance(v, str) and v in _CASES


def _check_patterns(v):
    return isinstance(v, list) and all(isinstance(p, str) for p in v)


def _check_max(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


_OPTIONS = {
    "require-description": {"columns": (False, _check_columns, "a bool")},
    "naming-convention": {
        "case": ("snake", _check_case, "one of " + ", ".join(_CASES)),
    },
    "pii-classification": {
        "patterns": (_DEFAULT_PII_PATTERNS, _check_patterns, "a list of strings"),
    },
    "max-columns": {"max": (200, _check_max, "a positive int")},
}


def rules():
    """Return (rule_id, default_severity) tuples in documented order."""
    return list(_RULES)


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _resolve_config(config):
    config = config or {}
    for key in config:
        if key != "rules":
            raise LintConfigError("unknown lint config key: %r" % (key,))
    configured = config.get("rules") or {}
    resolved = {}
    for rule_id, default in _RULES:
        opts = {name: spec[0] for name, spec in _OPTIONS.get(rule_id, {}).items()}
        resolved[rule_id] = [default, opts]
    for rule_id, value in configured.items():
        if rule_id not in _DEFAULT_SEVERITY:
            raise LintConfigError("unknown lint rule: %r" % (rule_id,))
        entry = resolved[rule_id]
        if isinstance(value, dict):
            severity = value.get("severity", entry[0])
            allowed = _OPTIONS.get(rule_id, {})
            for opt, optval in value.items():
                if opt == "severity":
                    continue
                if opt not in allowed:
                    raise LintConfigError(
                        "unknown option %r for lint rule %s" % (opt, rule_id))
                _, check, desc = allowed[opt]
                if not check(optval):
                    raise LintConfigError(
                        "option %r of lint rule %s must be %s, got %r"
                        % (opt, rule_id, desc, optval))
                entry[1][opt] = optval
        else:
            severity = value
        if severity not in _SEVERITIES:
            raise LintConfigError(
                "invalid severity %r for lint rule %s (expected off, warn or error)"
                % (severity, rule_id))
        entry[0] = severity
    return resolved


def lint(manifest, config=None):
    """Lint every entity node of `manifest`; return sorted LintFindings."""
    cfg = _resolve_config(config)
    findings = []
    nodes = _get(manifest, "nodes") or {}

    def active(rule_id):
        return cfg[rule_id][0] != "off"

    def emit(rule_id, uid, column, message):
        findings.append(LintFinding(rule_id, cfg[rule_id][0], uid, column, message))

    naming_re = _CASES[cfg["naming-convention"][1]["case"]]
    naming_case = cfg["naming-convention"][1]["case"]
    desc_columns = cfg["require-description"][1]["columns"]
    pii_patterns = [p.lower() for p in cfg["pii-classification"][1]["patterns"]]
    max_cols = cfg["max-columns"][1]["max"]

    for uid, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        name = _get(node, "name")
        columns = _get(node, "columns") or []
        pk = _get(node, "primary_key")

        if active("require-primary-key") and pk is None:
            emit("require-primary-key", uid, None,
                 "entity %s has no primary key" % name)

        if active("require-description"):
            if not (_get(node, "description") or "").strip():
                emit("require-description", uid, None,
                     "entity %s has no description" % name)
            if desc_columns:
                for col in columns:
                    cname = _get(col, "name")
                    if not (_get(col, "description") or "").strip():
                        emit("require-description", uid, cname,
                             "column %s.%s has no description" % (name, cname))

        if active("naming-convention") and naming_re is not None:
            if not naming_re.match(name or ""):
                emit("naming-convention", uid, None,
                     "entity %s name is not %s case" % (name, naming_case))
            for col in columns:
                cname = _get(col, "name")
                if not naming_re.match(cname or ""):
                    emit("naming-convention", uid, cname,
                         "column %s.%s name is not %s case"
                         % (name, cname, naming_case))

        if active("no-reserved-words"):
            if (name or "").lower() in _RESERVED:
                emit("no-reserved-words", uid, None,
                     "entity %s name is a reserved word" % name)
            for col in columns:
                cname = _get(col, "name")
                if (cname or "").lower() in _RESERVED:
                    emit("no-reserved-words", uid, cname,
                         "column %s.%s name is a reserved word" % (name, cname))

        if active("pii-classification"):
            for col in columns:
                cname = _get(col, "name")
                lowered = (cname or "").lower()
                if any(p in lowered for p in pii_patterns) and \
                        _get(col, "classification") not in _PII_OK:
                    emit("pii-classification", uid, cname,
                         "column %s.%s looks like personal data but is not classified"
                         % (name, cname))

        fks = _get(node, "foreign_keys") or []

        if active("fk-type-match"):
            local_types = {_get(c, "name"): _get(c, "type") for c in columns}
            for fk in fks:
                ref = nodes.get(_get(fk, "ref_unique_id"))
                if ref is None:
                    continue
                ref_types = {_get(c, "name"): _get(c, "type")
                             for c in (_get(ref, "columns") or [])}
                for col, refcol in zip(_get(fk, "columns") or [],
                                       _get(fk, "referenced_columns") or []):
                    if refcol in ref_types and local_types.get(col) != ref_types[refcol]:
                        emit("fk-type-match", uid, col,
                             "column %s.%s type %s differs from referenced %s.%s type %s"
                             % (name, col, local_types.get(col),
                                _get(ref, "name"), refcol, ref_types[refcol]))

        if active("fk-index"):
            candidates = []
            if pk is not None:
                candidates.append(list(_get(pk, "columns") or []))
            for uk in _get(node, "unique_keys") or []:
                candidates.append(list(_get(uk, "columns") or []))
            for ix in _get(node, "indexes") or []:
                candidates.append(list(_get(ix, "columns") or []))
            for fk in fks:
                fcols = list(_get(fk, "columns") or [])
                if not any(c[:len(fcols)] == fcols for c in candidates):
                    emit("fk-index", uid, None,
                         "entity %s foreign key %s has no supporting key or index"
                         % (name, _get(fk, "name")))

        if active("max-columns") and len(columns) > max_cols:
            emit("max-columns", uid, None,
                 "entity %s has %d columns, more than %d"
                 % (name, len(columns), max_cols))

        if active("require-owner") and not _get(node, "owner"):
            emit("require-owner", uid, None, "entity %s has no owner" % name)

    findings.sort(key=lambda f: (f.node, f.column is not None, f.column or "", f.rule))
    return findings
