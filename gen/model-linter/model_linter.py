"""Model linter: checks a compiled manifest against modelling standards."""

import re
from dataclasses import dataclass


class LintConfigError(ValueError):
    """Raised when the lint configuration is invalid."""


@dataclass(frozen=True)
class LintFinding:
    rule: str
    severity: str
    node: str
    column: object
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
    ("require-fixture", "off"),
]

_DEFAULTS = dict(_RULES)

_OPTIONS = {
    "require-description": {"columns": False},
    "naming-convention": {"case": "snake"},
    "pii-classification": {"patterns": None},
    "max-columns": {"max": 200},
}

_CASES = {
    "snake": re.compile(r"^[a-z][a-z0-9_]*$"),
    "upper_snake": re.compile(r"^[A-Z][A-Z0-9_]*$"),
    "camel": re.compile(r"^[a-z][a-zA-Z0-9]*$"),
    "pascal": re.compile(r"^[A-Z][a-zA-Z0-9]*$"),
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


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def rules():
    return list(_RULES)


def _severity(rule, value):
    if value is False:
        return "off"
    if isinstance(value, str) and value in ("off", "warn", "error"):
        return value
    raise LintConfigError(
        "invalid severity %r for rule %s (expected off, warn or error)" % (value, rule)
    )


def _check_option(rule, name, value):
    if name == "columns":
        if not isinstance(value, bool):
            raise LintConfigError("option columns of rule %s must be a bool, got %r" % (rule, value))
    elif name == "case":
        if not isinstance(value, str) or value not in _CASES:
            raise LintConfigError(
                "option case of rule %s must be one of snake, upper_snake, camel, pascal, any, got %r"
                % (rule, value)
            )
    elif name == "patterns":
        if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
            raise LintConfigError(
                "option patterns of rule %s must be a list of strings, got %r" % (rule, value)
            )
    elif name == "max":
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise LintConfigError(
                "option max of rule %s must be a positive int, got %r" % (rule, value)
            )


def _resolve(config):
    config = config or {}
    for key in config:
        if key != "rules":
            raise LintConfigError("unknown lint config key %r (only rules is allowed)" % (key,))
    settings = {}
    for rule, default in _RULES:
        settings[rule] = {"severity": default}
        settings[rule].update(_OPTIONS.get(rule, {}))
    for rule, value in (config.get("rules") or {}).items():
        if rule not in _DEFAULTS:
            raise LintConfigError("unknown lint rule %r" % (rule,))
        if isinstance(value, dict):
            allowed = _OPTIONS.get(rule, {})
            for name, opt in value.items():
                if name == "severity":
                    settings[rule]["severity"] = _severity(rule, opt)
                elif name in allowed:
                    _check_option(rule, name, opt)
                    settings[rule][name] = opt
                else:
                    raise LintConfigError("unknown option %r for rule %s" % (name, rule))
        else:
            settings[rule]["severity"] = _severity(rule, value)
    return settings


def lint(manifest, config=None, fixtures=None):
    settings = _resolve(config)
    sev = {rule: s["severity"] for rule, s in settings.items()}
    on = {rule for rule, s in sev.items() if s != "off"}

    covered = set()
    for fx in fixtures or []:
        name = _get(fx, "constraint")
        if name is not None:
            covered.add(name.lower())

    case_re = _CASES[settings["naming-convention"]["case"]]
    case_name = settings["naming-convention"]["case"]
    patterns = settings["pii-classification"]["patterns"]
    if patterns is None:
        patterns = DEFAULT_PII_PATTERNS
    patterns = [p.lower() for p in patterns]
    desc_columns = settings["require-description"]["columns"]
    max_cols = settings["max-columns"]["max"]

    nodes = _get(manifest, "nodes") or {}
    findings = []

    def add(rule, uid, column, message):
        findings.append(LintFinding(rule, sev[rule], uid, column, message))

    for node in nodes.values():
        if _get(node, "resource_type") != "entity":
            continue
        uid = _get(node, "unique_id")
        ename = _get(node, "name")
        columns = _get(node, "columns") or []
        pk = _get(node, "primary_key")
        uks = _get(node, "unique_keys") or []
        fks = _get(node, "foreign_keys") or []
        checks = _get(node, "checks") or []
        indexes = _get(node, "indexes") or []

        if "require-primary-key" in on and pk is None:
            add("require-primary-key", uid, None, "entity %s has no primary key" % ename)

        if "require-description" in on:
            if not (_get(node, "description") or "").strip():
                add("require-description", uid, None, "entity %s has no description" % ename)
            if desc_columns:
                for col in columns:
                    if not (_get(col, "description") or "").strip():
                        cname = _get(col, "name")
                        add("require-description", uid, cname,
                            "column %s of entity %s has no description" % (cname, ename))

        if "naming-convention" in on and case_re is not None:
            if not case_re.match(ename or ""):
                add("naming-convention", uid, None,
                    "entity %s does not follow %s naming" % (ename, case_name))
            for col in columns:
                cname = _get(col, "name")
                if not case_re.match(cname or ""):
                    add("naming-convention", uid, cname,
                        "column %s of entity %s does not follow %s naming" % (cname, ename, case_name))

        if "no-reserved-words" in on:
            if (ename or "").lower() in RESERVED_WORDS:
                add("no-reserved-words", uid, None, "entity %s is named with a reserved word" % ename)
            for col in columns:
                cname = _get(col, "name")
                if (cname or "").lower() in RESERVED_WORDS:
                    add("no-reserved-words", uid, cname,
                        "column %s of entity %s is named with a reserved word" % (cname, ename))

        if "pii-classification" in on:
            for col in columns:
                cname = _get(col, "name")
                lowered = (cname or "").lower()
                if any(p in lowered for p in patterns) and \
                        _get(col, "classification") not in _PROTECTED_CLASSIFICATIONS:
                    add("pii-classification", uid, cname,
                        "column %s of entity %s looks like personal data but is not classified"
                        % (cname, ename))

        if "fk-type-match" in on:
            local = {_get(c, "name"): c for c in columns}
            for fk in fks:
                ref = nodes.get(_get(fk, "ref_unique_id"))
                if ref is None:
                    continue
                ref_cols = {_get(c, "name"): c for c in (_get(ref, "columns") or [])}
                for cname, rname in zip(_get(fk, "columns") or [], _get(fk, "referenced_columns") or []):
                    if cname not in local or rname not in ref_cols:
                        continue
                    ltype = _get(local[cname], "type")
                    rtype = _get(ref_cols[rname], "type")
                    if ltype != rtype:
                        add("fk-type-match", uid, cname,
                            "column %s of entity %s has type %s but referenced column %s of %s has type %s"
                            % (cname, ename, ltype, rname, _get(ref, "name"), rtype))

        if "fk-index" in on:
            candidates = []
            if pk is not None:
                candidates.append(list(_get(pk, "columns") or []))
            for uk in uks:
                candidates.append(list(_get(uk, "columns") or []))
            for ix in indexes:
                candidates.append(list(_get(ix, "columns") or []))
            for fk in fks:
                fcols = list(_get(fk, "columns") or [])
                if not any(c[:len(fcols)] == fcols for c in candidates):
                    add("fk-index", uid, None,
                        "foreign key %s of entity %s is not covered by a key or index"
                        % (_get(fk, "name"), ename))

        if "max-columns" in on and len(columns) > max_cols:
            add("max-columns", uid, None,
                "entity %s has %d columns, more than %d" % (ename, len(columns), max_cols))

        if "require-owner" in on and not _get(node, "owner"):
            add("require-owner", uid, None, "entity %s has no owner" % ename)

        if "require-fixture" in on:
            constraints = []
            if pk is not None:
                constraints.append(pk)
            constraints.extend(uks)
            constraints.extend(fks)
            constraints.extend(checks)
            for con in constraints:
                cname = _get(con, "name")
                if cname is not None and cname.lower() in covered:
                    continue
                add("require-fixture", uid, None,
                    "constraint %s of entity %s has no fixture" % (cname, ename))

    findings.sort(key=lambda f: (f.node, f.column is not None, f.column or "", f.rule))
    return findings
