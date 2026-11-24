"""Model linter: checks a compiled manifest against modelling standards."""

import re
from dataclasses import dataclass
from typing import Optional


class LintConfigError(ValueError):
    pass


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

_RULE_DEFAULTS = dict(_RULES)

_SEVERITIES = ("off", "warn", "error")

_CASE_PATTERNS = {
    "snake": r"^[a-z][a-z0-9_]*$",
    "upper_snake": r"^[A-Z][A-Z0-9_]*$",
    "camel": r"^[a-z][a-zA-Z0-9]*$",
    "pascal": r"^[A-Z][a-zA-Z0-9]*$",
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

_PROTECTED_CLASSIFICATIONS = ("pii", "restricted", "confidential")


def _option_columns(value):
    return isinstance(value, bool)


def _option_case(value):
    return isinstance(value, str) and value in _CASE_PATTERNS


def _option_patterns(value):
    return isinstance(value, list) and all(isinstance(p, str) for p in value)


def _option_max(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


_RULE_OPTIONS = {
    "require-primary-key": {},
    "require-description": {"columns": (_option_columns, False)},
    "naming-convention": {"case": (_option_case, "snake")},
    "no-reserved-words": {},
    "pii-classification": {"patterns": (_option_patterns, DEFAULT_PII_PATTERNS)},
    "fk-type-match": {},
    "fk-index": {},
    "max-columns": {"max": (_option_max, 200)},
    "require-owner": {},
}


def rules():
    return list(_RULES)


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _check_severity(rule_id, severity):
    if severity not in _SEVERITIES:
        raise LintConfigError(
            "invalid severity %r for rule %s (expected off, warn or error)"
            % (severity, rule_id))
    return severity


def _resolve_config(config):
    config = config or {}
    for key in config:
        if key != "rules":
            raise LintConfigError("unknown lint config key %r" % (key,))
    user_rules = config.get("rules") or {}
    resolved = {}
    for rule_id, default_sev in _RULES:
        opts = {name: spec[1] for name, spec in _RULE_OPTIONS[rule_id].items()}
        resolved[rule_id] = [default_sev, opts]
    for rule_id, value in user_rules.items():
        if rule_id not in _RULE_DEFAULTS:
            raise LintConfigError("unknown lint rule %r" % (rule_id,))
        entry = resolved[rule_id]
        if isinstance(value, dict):
            for opt, opt_value in value.items():
                if opt == "severity":
                    entry[0] = _check_severity(rule_id, opt_value)
                    continue
                spec = _RULE_OPTIONS[rule_id].get(opt)
                if spec is None:
                    raise LintConfigError(
                        "unknown option %r for rule %s" % (opt, rule_id))
                if not spec[0](opt_value):
                    raise LintConfigError(
                        "invalid value %r for option %s of rule %s"
                        % (opt_value, opt, rule_id))
                entry[1][opt] = opt_value
        else:
            entry[0] = _check_severity(rule_id, value)
    return resolved


def lint(manifest, config=None):
    resolved = _resolve_config(config)
    active = {rid: v for rid, v in resolved.items() if v[0] != "off"}
    nodes = _get(manifest, "nodes") or {}
    findings = []

    def emit(rule, uid, column, message):
        findings.append(LintFinding(rule, active[rule][0], uid, column, message))

    naming_regex = None
    if "naming-convention" in active:
        pattern = _CASE_PATTERNS[active["naming-convention"][1]["case"]]
        if pattern is not None:
            naming_regex = re.compile(pattern)
    pii_patterns = None
    if "pii-classification" in active:
        pii_patterns = [p.lower() for p in active["pii-classification"][1]["patterns"]]

    for key, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        uid = _get(node, "unique_id") or key
        ename = _get(node, "name") or ""
        columns = _get(node, "columns") or []
        foreign_keys = _get(node, "foreign_keys") or []

        if "require-primary-key" in active and not _get(node, "primary_key"):
            emit("require-primary-key", uid, None,
                 "entity %s has no primary key" % ename)

        if "require-description" in active:
            if not (_get(node, "description") or "").strip():
                emit("require-description", uid, None,
                     "entity %s has no description" % ename)
            if active["require-description"][1]["columns"]:
                for col in columns:
                    if not (_get(col, "description") or "").strip():
                        cname = _get(col, "name") or ""
                        emit("require-description", uid, cname,
                             "column %s of entity %s has no description"
                             % (cname, ename))

        if naming_regex is not None:
            if not naming_regex.match(ename):
                emit("naming-convention", uid, None,
                     "entity name %s does not match the %s naming convention"
                     % (ename, active["naming-convention"][1]["case"]))
            for col in columns:
                cname = _get(col, "name") or ""
                if not naming_regex.match(cname):
                    emit("naming-convention", uid, cname,
                         "column %s of entity %s does not match the %s naming convention"
                         % (cname, ename, active["naming-convention"][1]["case"]))

        if "no-reserved-words" in active:
            if ename.lower() in RESERVED_WORDS:
                emit("no-reserved-words", uid, None,
                     "entity name %s is a reserved word" % ename)
            for col in columns:
                cname = _get(col, "name") or ""
                if cname.lower() in RESERVED_WORDS:
                    emit("no-reserved-words", uid, cname,
                         "column %s of entity %s is a reserved word"
                         % (cname, ename))

        if pii_patterns is not None:
            for col in columns:
                cname = _get(col, "name") or ""
                lowered = cname.lower()
                if (any(p in lowered for p in pii_patterns)
                        and _get(col, "classification") not in _PROTECTED_CLASSIFICATIONS):
                    emit("pii-classification", uid, cname,
                         "column %s of entity %s looks like personal data but is not classified"
                         % (cname, ename))

        if "fk-type-match" in active:
            local_types = {_get(c, "name"): _get(c, "type") for c in columns}
            for fk in foreign_keys:
                ref = nodes.get(_get(fk, "ref_unique_id"))
                if ref is None:
                    continue
                ref_types = {_get(c, "name"): _get(c, "type")
                             for c in (_get(ref, "columns") or [])}
                for local, remote in zip(_get(fk, "columns") or [],
                                         _get(fk, "referenced_columns") or []):
                    if remote in ref_types and local_types.get(local) != ref_types[remote]:
                        emit("fk-type-match", uid, local,
                             "column %s of entity %s has type %s but references %s of type %s"
                             % (local, ename, local_types.get(local), remote,
                                ref_types[remote]))

        if "fk-index" in active:
            candidates = []
            pk = _get(node, "primary_key")
            if pk:
                candidates.append(list(_get(pk, "columns") or []))
            for uk in _get(node, "unique_keys") or []:
                candidates.append(list(_get(uk, "columns") or []))
            for ix in _get(node, "indexes") or []:
                candidates.append(list(_get(ix, "columns") or []))
            for fk in foreign_keys:
                fk_cols = list(_get(fk, "columns") or [])
                if not any(c[:len(fk_cols)] == fk_cols for c in candidates):
                    emit("fk-index", uid, None,
                         "foreign key %s of entity %s is not covered by a key or index"
                         % (_get(fk, "name"), ename))

        if "max-columns" in active:
            limit = active["max-columns"][1]["max"]
            if len(columns) > limit:
                emit("max-columns", uid, None,
                     "entity %s has %d columns (max %d)" % (ename, len(columns), limit))

        if "require-owner" in active and not _get(node, "owner"):
            emit("require-owner", uid, None, "entity %s has no owner" % ename)

    findings.sort(key=lambda f: (f.node, f.column is not None, f.column or "", f.rule))
    return findings
