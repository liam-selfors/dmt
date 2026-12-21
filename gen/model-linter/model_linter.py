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
    ("require-fixture", "off"),
]

_DEFAULTS = dict(_RULES)

_SEVERITIES = ("off", "warn", "error")

_CASES = {
    "snake": re.compile(r"^[a-z][a-z0-9_]*$"),
    "upper_snake": re.compile(r"^[A-Z][A-Z0-9_]*$"),
    "camel": re.compile(r"^[a-z][a-zA-Z0-9]*$"),
    "pascal": re.compile(r"^[A-Z][a-zA-Z0-9]*$"),
    "any": None,
}

_DEFAULT_PII = [
    "email", "phone", "ssn", "social_security", "birth", "dob", "address",
    "first_name", "last_name", "full_name", "passport", "tax_id",
    "national_id", "ip_address",
]

_RESERVED = frozenset("""
all alter and as asc between by case check column comment connect constraint
create current_date current_timestamp current_user default delete desc
distinct drop else end false foreign from grant group having in index insert
into is join key level like limit not null offset on or order partition
primary range references rownum rows select session_user start sysdate table
then to true union unique update user values when where window with
""".split())

_PII_OK = ("pii", "restricted", "confidential")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _check_columns(value):
    return isinstance(value, bool)


def _check_case(value):
    return isinstance(value, str) and value in _CASES


def _check_patterns(value):
    return isinstance(value, list) and all(isinstance(p, str) for p in value)


def _check_max(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


_OPTIONS = {
    "require-description": {"columns": (_check_columns, False)},
    "naming-convention": {"case": (_check_case, "snake")},
    "pii-classification": {"patterns": (_check_patterns, _DEFAULT_PII)},
    "max-columns": {"max": (_check_max, 200)},
}


def rules():
    return list(_RULES)


def _resolve_config(config):
    config = config or {}
    for key in config:
        if key != "rules":
            raise LintConfigError("unknown lint config key: %r" % (key,))
    raw = config.get("rules") or {}
    resolved = {}
    for rule_id, default in _RULES:
        opts = {name: spec[1] for name, spec in _OPTIONS.get(rule_id, {}).items()}
        resolved[rule_id] = (default, opts)
    for rule_id, value in raw.items():
        if rule_id not in _DEFAULTS:
            raise LintConfigError("unknown lint rule: %r" % (rule_id,))
        severity, opts = resolved[rule_id]
        if isinstance(value, dict):
            allowed = _OPTIONS.get(rule_id, {})
            for name, opt_value in value.items():
                if name == "severity":
                    severity = opt_value
                    continue
                if name not in allowed:
                    raise LintConfigError(
                        "unknown option %r for lint rule %r" % (name, rule_id))
                if not allowed[name][0](opt_value):
                    raise LintConfigError(
                        "invalid value %r for option %r of lint rule %r"
                        % (opt_value, name, rule_id))
                opts[name] = opt_value
        else:
            severity = value
        if severity not in _SEVERITIES:
            raise LintConfigError(
                "invalid severity %r for lint rule %r" % (severity, rule_id))
        resolved[rule_id] = (severity, opts)
    return resolved


def lint(manifest, config=None, fixtures=None):
    cfg = _resolve_config(config)
    covered = set()
    for fx in fixtures or []:
        name = _g(fx, "constraint")
        if name is not None:
            covered.add(name.lower())

    nodes = _g(manifest, "nodes") or {}
    findings = []

    def active(rule_id):
        return cfg[rule_id][0] != "off"

    def add(rule_id, uid, column, message):
        findings.append(LintFinding(rule_id, cfg[rule_id][0], uid, column, message))

    for uid, node in nodes.items():
        if _g(node, "resource_type") != "entity":
            continue
        ename = _g(node, "name")
        columns = _g(node, "columns") or []
        pk = _g(node, "primary_key")
        uks = _g(node, "unique_keys") or []
        fks = _g(node, "foreign_keys") or []
        checks = _g(node, "checks") or []
        indexes = _g(node, "indexes") or []

        if active("require-primary-key") and pk is None:
            add("require-primary-key", uid, None,
                "entity %s has no primary key" % ename)

        if active("require-description"):
            if not (_g(node, "description") or "").strip():
                add("require-description", uid, None,
                    "entity %s has no description" % ename)
            if cfg["require-description"][1]["columns"]:
                for col in columns:
                    if not (_g(col, "description") or "").strip():
                        cname = _g(col, "name")
                        add("require-description", uid, cname,
                            "column %s of entity %s has no description"
                            % (cname, ename))

        if active("naming-convention"):
            case = cfg["naming-convention"][1]["case"]
            pattern = _CASES[case]
            if pattern is not None:
                if not pattern.match(ename or ""):
                    add("naming-convention", uid, None,
                        "entity %s does not match %s case" % (ename, case))
                for col in columns:
                    cname = _g(col, "name")
                    if not pattern.match(cname or ""):
                        add("naming-convention", uid, cname,
                            "column %s of entity %s does not match %s case"
                            % (cname, ename, case))

        if active("no-reserved-words"):
            if (ename or "").lower() in _RESERVED:
                add("no-reserved-words", uid, None,
                    "entity %s is named with a reserved word" % ename)
            for col in columns:
                cname = _g(col, "name")
                if (cname or "").lower() in _RESERVED:
                    add("no-reserved-words", uid, cname,
                        "column %s of entity %s is named with a reserved word"
                        % (cname, ename))

        if active("pii-classification"):
            patterns = [p.lower() for p in cfg["pii-classification"][1]["patterns"]]
            for col in columns:
                cname = _g(col, "name")
                lowered = (cname or "").lower()
                if (any(p in lowered for p in patterns)
                        and _g(col, "classification") not in _PII_OK):
                    add("pii-classification", uid, cname,
                        "column %s of entity %s looks like personal data but "
                        "is not classified" % (cname, ename))

        if active("fk-type-match"):
            col_types = {_g(c, "name"): _g(c, "type") for c in columns}
            for fk in fks:
                ref_id = _g(fk, "ref_unique_id")
                ref = nodes.get(ref_id)
                if ref is None:
                    continue
                ref_types = {_g(c, "name"): _g(c, "type")
                             for c in (_g(ref, "columns") or [])}
                for cname, rname in zip(_g(fk, "columns") or [],
                                        _g(fk, "referenced_columns") or []):
                    if rname in ref_types and col_types.get(cname) != ref_types[rname]:
                        add("fk-type-match", uid, cname,
                            "column %s of entity %s has type %s but referenced "
                            "column %s of %s has type %s"
                            % (cname, ename, col_types.get(cname), rname,
                               ref_id, ref_types[rname]))

        if active("fk-index"):
            candidates = []
            if pk is not None:
                candidates.append(list(_g(pk, "columns") or []))
            candidates.extend(list(_g(k, "columns") or []) for k in uks)
            candidates.extend(list(_g(i, "columns") or []) for i in indexes)
            for fk in fks:
                fcols = list(_g(fk, "columns") or [])
                if not any(c[:len(fcols)] == fcols for c in candidates):
                    add("fk-index", uid, None,
                        "foreign key %s of entity %s has no supporting index"
                        % (_g(fk, "name"), ename))

        if active("max-columns"):
            limit = cfg["max-columns"][1]["max"]
            if len(columns) > limit:
                add("max-columns", uid, None,
                    "entity %s has %d columns, more than %d"
                    % (ename, len(columns), limit))

        if active("require-owner") and not _g(node, "owner"):
            add("require-owner", uid, None, "entity %s has no owner" % ename)

        if active("require-fixture"):
            constraints = ([pk] if pk is not None else []) + list(uks) \
                + list(fks) + list(checks)
            for con in constraints:
                cname = _g(con, "name")
                if (cname or "").lower() not in covered:
                    add("require-fixture", uid, None,
                        "constraint %s of entity %s has no fixture"
                        % (cname, ename))

    findings.sort(key=lambda f: (f.node, f.column is not None,
                                 f.column or "", f.rule))
    return findings
