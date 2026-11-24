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

_DEFAULTS = dict(_RULES)

_SEVERITIES = ("off", "warn", "error")

_CASE_PATTERNS = {
    "snake": re.compile(r"[a-z][a-z0-9_]*"),
    "upper_snake": re.compile(r"[A-Z][A-Z0-9_]*"),
    "camel": re.compile(r"[a-z][a-zA-Z0-9]*"),
    "pascal": re.compile(r"[A-Z][a-zA-Z0-9]*"),
    "any": None,
}

DEFAULT_PII_PATTERNS = [
    "email", "phone", "ssn", "social_security", "birth", "dob", "address",
    "first_name", "last_name", "full_name", "passport", "tax_id",
    "national_id", "ip_address",
]

RESERVED_WORDS = frozenset([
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
    return isinstance(v, str) and v in _CASE_PATTERNS


def _check_patterns(v):
    return isinstance(v, list) and all(isinstance(p, str) for p in v)


def _check_max(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


_OPTIONS = {
    "require-description": {"columns": (_check_columns, False, "a bool")},
    "naming-convention": {
        "case": (_check_case, "snake",
                 "one of snake, upper_snake, camel, pascal, any"),
    },
    "pii-classification": {
        "patterns": (_check_patterns, DEFAULT_PII_PATTERNS,
                     "a list of strings"),
    },
    "max-columns": {"max": (_check_max, 200, "a positive int")},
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
            raise LintConfigError("unknown top-level lint config key: %r" % (key,))
    configured = config.get("rules") or {}
    resolved = {}
    for rule_id, default in _RULES:
        opts = {name: spec[1] for name, spec in _OPTIONS.get(rule_id, {}).items()}
        resolved[rule_id] = [default, opts]
    for rule_id, value in configured.items():
        if rule_id not in _DEFAULTS:
            raise LintConfigError("unknown lint rule: %r" % (rule_id,))
        entry = resolved[rule_id]
        if isinstance(value, dict):
            severity = value.get("severity", _DEFAULTS[rule_id])
            allowed = _OPTIONS.get(rule_id, {})
            for opt, opt_val in value.items():
                if opt == "severity":
                    continue
                if opt not in allowed:
                    raise LintConfigError(
                        "unknown option %r for lint rule %r" % (opt, rule_id))
                check, _default, desc = allowed[opt]
                if not check(opt_val):
                    raise LintConfigError(
                        "option %r of lint rule %r must be %s, got %r"
                        % (opt, rule_id, desc, opt_val))
                entry[1][opt] = opt_val
        else:
            severity = value
        if severity not in _SEVERITIES:
            raise LintConfigError(
                "invalid severity %r for lint rule %r (expected off, warn or error)"
                % (severity, rule_id))
        entry[0] = severity
    return resolved


def _blank(text):
    return not (text or "").strip()


def lint(manifest, config=None):
    """Lint every entity node of the manifest; return sorted LintFindings."""
    cfg = _resolve_config(config)
    active = {rid: v for rid, v in cfg.items() if v[0] != "off"}
    nodes = _get(manifest, "nodes") or {}
    findings = []

    def add(rule, uid, column, message):
        findings.append(LintFinding(rule, active[rule][0], uid, column, message))

    case_re = None
    if "naming-convention" in active:
        case_re = _CASE_PATTERNS[active["naming-convention"][1]["case"]]
    pii_patterns = []
    if "pii-classification" in active:
        pii_patterns = [p.lower() for p in active["pii-classification"][1]["patterns"]]

    for key, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        uid = _get(node, "unique_id") or key
        name = _get(node, "name")
        columns = _get(node, "columns") or []
        foreign_keys = _get(node, "foreign_keys") or []
        primary_key = _get(node, "primary_key")

        if "require-primary-key" in active and primary_key is None:
            add("require-primary-key", uid, None,
                "entity %s has no primary key" % name)

        if "require-description" in active:
            if _blank(_get(node, "description")):
                add("require-description", uid, None,
                    "entity %s has no description" % name)
            if active["require-description"][1]["columns"]:
                for col in columns:
                    if _blank(_get(col, "description")):
                        cname = _get(col, "name")
                        add("require-description", uid, cname,
                            "column %s.%s has no description" % (name, cname))

        if case_re is not None:
            case = active["naming-convention"][1]["case"]
            if not case_re.fullmatch(name or ""):
                add("naming-convention", uid, None,
                    "entity %s does not follow %s case" % (name, case))
            for col in columns:
                cname = _get(col, "name")
                if not case_re.fullmatch(cname or ""):
                    add("naming-convention", uid, cname,
                        "column %s.%s does not follow %s case" % (name, cname, case))

        if "no-reserved-words" in active:
            if (name or "").lower() in RESERVED_WORDS:
                add("no-reserved-words", uid, None,
                    "entity %s is named with a reserved word" % name)
            for col in columns:
                cname = _get(col, "name")
                if (cname or "").lower() in RESERVED_WORDS:
                    add("no-reserved-words", uid, cname,
                        "column %s.%s is named with a reserved word" % (name, cname))

        if "pii-classification" in active:
            for col in columns:
                cname = _get(col, "name")
                lowered = (cname or "").lower()
                if any(p in lowered for p in pii_patterns) and \
                        _get(col, "classification") not in _PII_OK:
                    add("pii-classification", uid, cname,
                        "column %s.%s looks like personal data but is not classified "
                        "pii, restricted or confidential" % (name, cname))

        if "fk-type-match" in active:
            local_types = {_get(c, "name"): _get(c, "type") for c in columns}
            for fk in foreign_keys:
                ref = nodes.get(_get(fk, "ref_unique_id"))
                if ref is None:
                    continue
                ref_types = {_get(c, "name"): _get(c, "type")
                             for c in (_get(ref, "columns") or [])}
                for lc, rc in zip(_get(fk, "columns") or [],
                                  _get(fk, "referenced_columns") or []):
                    if rc in ref_types and local_types.get(lc) != ref_types[rc]:
                        add("fk-type-match", uid, lc,
                            "column %s.%s type %s differs from referenced %s.%s type %s"
                            % (name, lc, local_types.get(lc), _get(ref, "name"),
                               rc, ref_types[rc]))

        if "fk-index" in active:
            candidates = []
            if primary_key is not None:
                candidates.append(list(_get(primary_key, "columns") or []))
            for uk in _get(node, "unique_keys") or []:
                candidates.append(list(_get(uk, "columns") or []))
            for ix in _get(node, "indexes") or []:
                candidates.append(list(_get(ix, "columns") or []))
            for fk in foreign_keys:
                fk_cols = list(_get(fk, "columns") or [])
                n = len(fk_cols)
                if not any(c[:n] == fk_cols for c in candidates):
                    add("fk-index", uid, None,
                        "entity %s foreign key %s (%s) is not covered by a key or index"
                        % (name, _get(fk, "name"), ", ".join(fk_cols)))

        if "max-columns" in active:
            limit = active["max-columns"][1]["max"]
            if len(columns) > limit:
                add("max-columns", uid, None,
                    "entity %s has %d columns, more than %d"
                    % (name, len(columns), limit))

        if "require-owner" in active and not _get(node, "owner"):
            add("require-owner", uid, None, "entity %s has no owner" % name)

    findings.sort(key=lambda f: (f.node, f.column is not None, f.column or "", f.rule))
    return findings
