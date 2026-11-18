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

_PROTECTED_CLASSIFICATIONS = ("pii", "restricted", "confidential")

_RESERVED_WORDS = frozenset([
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


def _check_columns(value):
    return isinstance(value, bool)


def _check_case(value):
    return isinstance(value, str) and value in _CASES


def _check_patterns(value):
    return isinstance(value, list) and all(isinstance(p, str) for p in value)


def _check_max(value):
    return type(value) is int and value > 0


_OPTIONS = {
    "require-primary-key": {},
    "require-description": {"columns": (_check_columns, False)},
    "naming-convention": {"case": (_check_case, "snake")},
    "no-reserved-words": {},
    "pii-classification": {"patterns": (_check_patterns, _DEFAULT_PII_PATTERNS)},
    "fk-type-match": {},
    "fk-index": {},
    "max-columns": {"max": (_check_max, 200)},
    "require-owner": {},
}


def rules():
    """Return (rule_id, default_severity) tuples in documented order."""
    return list(_RULES)


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _resolve_config(config):
    config = config or {}
    for key in config:
        if key != "rules":
            raise LintConfigError("unknown lint config key: %r" % (key,))
    configured = config.get("rules") or {}
    for rule_id in configured:
        if rule_id not in _OPTIONS:
            raise LintConfigError("unknown lint rule: %r" % (rule_id,))

    resolved = {}
    for rule_id, default_severity in _RULES:
        spec = _OPTIONS[rule_id]
        options = {name: default for name, (_, default) in spec.items()}
        severity = default_severity
        if rule_id in configured:
            value = configured[rule_id]
            if isinstance(value, dict):
                severity = value.get("severity", default_severity)
                for name, opt_value in value.items():
                    if name == "severity":
                        continue
                    if name not in spec:
                        raise LintConfigError(
                            "unknown option %r for lint rule %s" % (name, rule_id))
                    if not spec[name][0](opt_value):
                        raise LintConfigError(
                            "invalid value %r for option %r of lint rule %s"
                            % (opt_value, name, rule_id))
                    options[name] = opt_value
            else:
                severity = value
            if severity not in _SEVERITIES:
                raise LintConfigError(
                    "invalid severity %r for lint rule %s" % (severity, rule_id))
        if severity != "off":
            resolved[rule_id] = (severity, options)
    return resolved


def _is_prefix(fk_columns, columns):
    return list(columns or [])[:len(fk_columns)] == fk_columns


def _lint_node(uid, node, nodes, active, out):
    name = _g(node, "name")
    columns = list(_g(node, "columns") or [])

    def emit(rule, column, message):
        out.append(LintFinding(rule, active[rule][0], uid, column, message))

    if "require-primary-key" in active and _g(node, "primary_key") is None:
        emit("require-primary-key", None, "entity %s has no primary key" % name)

    if "require-description" in active:
        if not (_g(node, "description") or "").strip():
            emit("require-description", None, "entity %s has no description" % name)
        if active["require-description"][1]["columns"]:
            for col in columns:
                if not (_g(col, "description") or "").strip():
                    cname = _g(col, "name")
                    emit("require-description", cname,
                         "entity %s column %s has no description" % (name, cname))

    if "naming-convention" in active:
        case = active["naming-convention"][1]["case"]
        pattern = _CASES[case]
        if pattern is not None:
            if not pattern.match(name or ""):
                emit("naming-convention", None,
                     "entity %s does not follow %s naming" % (name, case))
            for col in columns:
                cname = _g(col, "name")
                if not pattern.match(cname or ""):
                    emit("naming-convention", cname,
                         "entity %s column %s does not follow %s naming"
                         % (name, cname, case))

    if "no-reserved-words" in active:
        if (name or "").lower() in _RESERVED_WORDS:
            emit("no-reserved-words", None,
                 "entity %s is named with a reserved word" % name)
        for col in columns:
            cname = _g(col, "name")
            if (cname or "").lower() in _RESERVED_WORDS:
                emit("no-reserved-words", cname,
                     "entity %s column %s is named with a reserved word"
                     % (name, cname))

    if "pii-classification" in active:
        patterns = [p.lower() for p in active["pii-classification"][1]["patterns"]]
        for col in columns:
            cname = _g(col, "name")
            lowered = (cname or "").lower()
            if (any(p in lowered for p in patterns)
                    and _g(col, "classification") not in _PROTECTED_CLASSIFICATIONS):
                emit("pii-classification", cname,
                     "entity %s column %s looks like personal data but is not classified"
                     % (name, cname))

    foreign_keys = list(_g(node, "foreign_keys") or [])

    if "fk-type-match" in active:
        local_types = {_g(c, "name"): _g(c, "type") for c in columns}
        for fk in foreign_keys:
            ref = nodes.get(_g(fk, "ref_unique_id"))
            if ref is None:
                continue
            ref_types = {_g(c, "name"): _g(c, "type")
                         for c in (_g(ref, "columns") or [])}
            for cname, rname in zip(_g(fk, "columns") or [],
                                    _g(fk, "referenced_columns") or []):
                if rname in ref_types and local_types.get(cname) != ref_types[rname]:
                    emit("fk-type-match", cname,
                         "entity %s column %s type %s differs from referenced %s.%s type %s"
                         % (name, cname, local_types.get(cname),
                            _g(ref, "name"), rname, ref_types[rname]))

    if "fk-index" in active:
        candidates = []
        pk = _g(node, "primary_key")
        if pk is not None:
            candidates.append(_g(pk, "columns"))
        for uk in _g(node, "unique_keys") or []:
            candidates.append(_g(uk, "columns"))
        for ix in _g(node, "indexes") or []:
            candidates.append(_g(ix, "columns"))
        for fk in foreign_keys:
            fk_columns = list(_g(fk, "columns") or [])
            if not any(_is_prefix(fk_columns, cand) for cand in candidates):
                emit("fk-index", None,
                     "entity %s foreign key %s is not covered by a key or index"
                     % (name, _g(fk, "name")))

    if "max-columns" in active:
        limit = active["max-columns"][1]["max"]
        if len(columns) > limit:
            emit("max-columns", None,
                 "entity %s has %d columns, more than %d" % (name, len(columns), limit))

    if "require-owner" in active and not _g(node, "owner"):
        emit("require-owner", None, "entity %s has no owner" % name)


def lint(manifest, config=None):
    """Lint every entity node of `manifest`; return sorted LintFindings."""
    active = _resolve_config(config)
    nodes = _g(manifest, "nodes") or {}
    findings = []
    for uid, node in nodes.items():
        if _g(node, "resource_type") != "entity":
            continue
        _lint_node(uid, node, nodes, active, findings)
    findings.sort(key=lambda f: (f.node, f.column is not None, f.column or "", f.rule))
    return findings
