"""Reverse engineer: turns a catalog into dmt model files, one per table."""

import importlib.util
import os
import re
import sys
from decimal import Decimal

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog can't be turned into model files, or files exist."""


_AUDIT_TABLES = ("dmt_audit", "dmt_deploy_lock")
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_IDENTITY_TYPES = ("smallint", "integer", "bigint")
_NUMERIC_CASTS = ("smallint", "integer", "bigint", "numeric", "real", "double precision")
_COLUMN_CASTS = ("text", "numeric", "double precision")
_TYPE_WORDS = ("precision", "varying", "with", "without", "time", "zone")
_KIND_WORDS = {"primary_key": "primary key", "unique": "unique key", "foreign_key": "foreign key"}
_EXTENSION_LINE = (
    "extension {name} is installed in schema {schema}; add it to dmt_project.yml "
    "under postgres: extensions if the model needs it"
)
_CLASH_LINE = "tables {names} differ only in case; dmt can't manage them, so neither was imported"


# --------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(cur) != "gen" and os.path.dirname(cur) != cur:
        cur = os.path.dirname(cur)
    return os.path.dirname(cur)


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not (base and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    package = os.path.join(base, name, "__init__.py")
    if os.path.isfile(package):
        path, search = package, [os.path.dirname(package)]
    else:
        path, search = os.path.join(base, name + ".py"), None
    current = sys.modules.get(name)
    current_file = getattr(current, "__file__", None)
    if current_file and os.path.realpath(current_file) == os.path.realpath(path):
        return current
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _folder(fold_case):
    if fold_case == "lower":
        return str.lower
    return lambda s: s


# --------------------------------------------------------------------------
# YAML output


class _DQ(str):
    """A string written in YAML's double-quoted style."""


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def _represent_dq(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style='"')


_Dumper.add_representer(_DQ, _represent_dq)


def _quoted(text):
    if "'" in text:
        return _DQ(text)
    return text


def _dump(entity):
    return yaml.dump(
        {"version": 1, "entities": [entity]},
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=float("inf"),
        default_flow_style=False,
    )


def _escape(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        pair = text[i:i + 2]
        if pair in ("{{", "{%", "{#"):
            out.append("{{ '" + pair + "' }}")
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


# --------------------------------------------------------------------------
# defaults (R-REV-012)


def _mask(text):
    out = []
    quote = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote is None:
            if ch in "'\"":
                quote = ch
            out.append(ch)
            i += 1
        elif ch == quote and text[i + 1:i + 2] == quote:
            out.append("__")
            i += 2
        elif ch == quote:
            quote = None
            out.append(ch)
            i += 1
        else:
            out.append("_")
            i += 1
    return "".join(out)


_CAST_TYPE_RE = re.compile(
    r'\s*(?:"[^"]*"|[A-Za-z_][A-Za-z0-9_$]*)'
    r'(?:\s*\.\s*(?:"[^"]*"|[A-Za-z_][A-Za-z0-9_$]*))*'
    r'(?:\s+(?:precision|varying|with|without|time|zone)\b)*'
    r'\s*(\()?',
    re.I,
)
_BREAK_RE = re.compile(r"[ \t]*[\r\n][\r\n \t]*")


def _cast_matters(default, printed):
    masked = _mask(printed)
    starts = [m.end() for m in re.finditer("::", masked)]
    if not starts:
        return False
    if default in ("current_timestamp", "current_date") or len(starts) > 1:
        return True
    m = _CAST_TYPE_RE.match(masked, starts[0])
    return bool(m and m.group(1))


def _collapse(text):
    masked = _mask(text)
    out = []
    last = 0
    for m in _BREAK_RE.finditer(masked):
        out.append(text[last:m.start()])
        out.append(" ")
        last = m.end()
    out.append(text[last:])
    return "".join(out).strip()


def _default(col, listed, mc):
    value = _g(col, "default")
    if value is None or _g(col, "identity") or listed:
        return None, None
    text = str(value)
    printed = _g(col, "default_printed")
    if printed is None:
        printed = text
    if mc.default_problem(text) is None and not _cast_matters(text, printed):
        return _quoted(text), None
    sql = _collapse(printed)
    problem = mc.default_problem(sql, raw=True)
    if problem is not None:
        return None, problem
    return {"sql": _quoted(sql)}, None


# --------------------------------------------------------------------------
# value lists (R-REV-011)


_TOKEN_RE = re.compile(
    r"\s+"
    r"|(?P<str>'(?:[^']|'')*')"
    r'|(?P<qid>"(?:[^"]|"")*")'
    r"|(?P<num>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"|(?P<id>[A-Za-z_][A-Za-z0-9_$]*)"
    r"|(?P<op>::|[()\[\],=+\-.])"
    r"|(?P<other>.)",
    re.S,
)
_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


class _NoMatch(Exception):
    pass


def _tokenize(text):
    tokens = []
    for m in _TOKEN_RE.finditer(text):
        kind = m.lastgroup
        if kind is None:
            continue
        value = m.group(kind)
        if kind == "str":
            value = value[1:-1].replace("''", "'")
        elif kind == "qid":
            value = value[1:-1].replace('""', '"')
        tokens.append((kind, value))
    return tokens


class _Parser:
    def __init__(self, tokens, column):
        self.toks = tokens
        self.pos = 0
        self.column = column

    def _peek(self):
        if self.pos < len(self.toks):
            return self.toks[self.pos]
        return ("end", "")

    def _op(self, text):
        if self._peek() == ("op", text):
            self.pos += 1
            return True
        return False

    def _expect(self, text):
        if not self._op(text):
            raise _NoMatch

    def _kw(self, word):
        kind, value = self._peek()
        if kind == "id" and value.lower() == word:
            self.pos += 1
            return True
        return False

    def parse(self):
        values = self._expr()
        if self.pos != len(self.toks):
            raise _NoMatch
        return values

    def _expr(self):
        save = self.pos
        if self._op("("):
            try:
                values = self._expr()
                self._expect(")")
                return values
            except _NoMatch:
                self.pos = save
        return self._comparison()

    def _comparison(self):
        self._col()
        if self._kw("in"):
            self._expect("(")
            return self._values(")")
        self._expect("=")
        if self._kw("any"):
            self._expect("(")
            values = self._array()
            self._expect(")")
            return values
        return [self._value()]

    def _col(self):
        if self._op("("):
            self._col()
            self._expect(")")
        else:
            kind, value = self._peek()
            if not ((kind == "id" and value.lower() == self.column.lower())
                    or (kind == "qid" and value == self.column)):
                raise _NoMatch
            self.pos += 1
        if self._op("::"):
            if self._typename() not in _COLUMN_CASTS:
                raise _NoMatch

    def _name_part(self):
        kind, value = self._peek()
        if kind == "id":
            self.pos += 1
            return value.lower()
        if kind == "qid":
            self.pos += 1
            return value
        raise _NoMatch

    def _typename(self):
        parts = [self._name_part()]
        while self._op("."):
            parts.append(self._name_part())
        name = ".".join(parts)
        while True:
            kind, value = self._peek()
            if kind == "id" and value.lower() in _TYPE_WORDS:
                name += " " + value.lower()
                self.pos += 1
            else:
                break
        if self._peek() == ("op", "("):
            raise _NoMatch
        return name

    def _array(self):
        if self._op("("):
            values = self._array()
            self._expect(")")
        else:
            if not self._kw("array"):
                raise _NoMatch
            self._expect("[")
            values = self._values("]")
        if self._op("::"):
            self._typename()
            self._expect("[")
            self._expect("]")
        return values

    def _values(self, close):
        values = [self._value()]
        while self._op(","):
            values.append(self._value())
        self._expect(close)
        return values

    def _value(self):
        if self._op("("):
            literal, casts = self._value()
            self._expect(")")
        else:
            literal, casts = self._literal(), []
        while self._op("::"):
            casts.append(self._typename())
        return literal, casts

    def _literal(self):
        kind, value = self._peek()
        if kind == "str":
            self.pos += 1
            return ("str", value)
        if kind == "id" and value.lower() in ("true", "false"):
            self.pos += 1
            return ("bool", value.lower() == "true")
        sign = ""
        if kind == "op" and value in ("+", "-"):
            sign = value
            self.pos += 1
            kind, value = self._peek()
        if kind == "num":
            self.pos += 1
            return ("num", sign + value)
        raise _NoMatch


def _number(text):
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    number = float(text)
    if Decimal(repr(number)) == Decimal(text):
        return number
    return text


def _convert(literal, casts):
    kind, value = literal
    if kind == "bool":
        return value
    if kind == "num":
        return _number(value)
    if casts and casts[0] in _NUMERIC_CASTS and _NUMBER_RE.fullmatch(value):
        return _number(value)
    return value


def _value_list(expression, column):
    try:
        found = _Parser(_tokenize(expression), column).parse()
    except _NoMatch:
        return None
    return [_convert(literal, casts) for literal, casts in found]


def _values_name(check_name, table, column):
    expected = f"ck_{table}_{column}_values".lower()
    got = (check_name or "").lower()
    return got == expected or (len(got) >= 63 and expected.startswith(got))


# --------------------------------------------------------------------------
# one table


def _key_name(obj, keep, fold):
    name = _g(obj, "name")
    if keep and _NAME_RE.match(name or ""):
        return fold(name)
    return None


def _process(node, nodes, fold, keep_names, fk_enforcement, keep_index_names, adapter_type, mc):
    schema = _g(node, "schema")
    name = _g(node, "name")
    where = f"{schema}.{name}"
    unmodelled = _g(_g(node, "meta") or {}, "unmodelled") or []
    for entry in unmodelled:
        if _g(entry, "kind") == "table":
            return None, None, [f"skipped table {where}: {_g(entry, 'reason')}"]

    lines = []
    for entry in unmodelled:
        kind = _g(entry, "kind")
        entry_name = _g(entry, "name")
        if kind == "default":
            obj = f"default of {entry_name} on {where}"
        else:
            obj = f"{_KIND_WORDS.get(kind, kind)} {entry_name} on {where}"
        lines.append(f"skipped {obj}: {_g(entry, 'reason')}")
    left_out = {(_g(e, "kind"), _g(e, "name")) for e in unmodelled}
    default_listed = {n for k, n in left_out if k == "default"}

    columns = [c for c in (_g(node, "columns") or []) if ("column", _g(c, "name")) not in left_out]
    pk = _g(node, "primary_key")
    if pk is not None and ("primary_key", _g(pk, "name")) in left_out:
        pk = None
    pk_cols = list(_g(pk, "columns") or []) if pk is not None else []
    checks = [c for c in (_g(node, "checks") or []) if ("check", _g(c, "name")) not in left_out]

    taken = set()
    col_values = {}
    for col in columns:
        cname = _g(col, "name")
        found = None
        for i, chk in enumerate(checks):
            if keep_names and not _values_name(_g(chk, "name"), name, cname):
                continue
            values = _value_list(_g(chk, "expression"), cname)
            if values is not None:
                found = (i, values)
                break
        if _g(_g(col, "meta") or {}, "enum_type"):
            labels = list(_g(col, "accepted_values") or [])
            col_values[cname] = labels
            if found is not None and sorted(map(repr, found[1])) == sorted(map(repr, labels)):
                taken.add(found[0])
        elif found is not None:
            col_values[cname] = found[1]
            taken.add(found[0])

    default_lines = []
    col_entries = []
    for col in columns:
        cname = _g(col, "name")
        ctype = _g(col, "type")
        entry = {"name": fold(cname), "type": ctype}
        if cname in col_values:
            entry["accepted_values"] = col_values[cname]
        if not _g(col, "nullable", True) and cname not in pk_cols:
            entry["nullable"] = False
        default, problem = _default(col, cname in default_listed, mc)
        if default is not None:
            entry["default"] = default
        if problem is not None:
            default_lines.append(f"skipped default of {cname} on {where}: {problem}")
        if _g(col, "identity") and ctype in _IDENTITY_TYPES:
            entry["identity"] = True
        if _g(col, "description"):
            entry["description"] = _g(col, "description")
        col_entries.append(entry)

    written_cols = [e["name"] for e in col_entries]
    check_lines = []
    out_checks = []
    for i, chk in enumerate(checks):
        if i in taken:
            continue
        expression = _g(chk, "expression")
        if adapter_type is not None:
            problem = mc.check_problem(expression, written_cols, adapter_type)
            if problem is not None:
                check_lines.append(f"skipped check {_g(chk, 'name')} on {where}: {problem}")
                continue
        item = {}
        if keep_names and _g(chk, "name"):
            item["name"] = fold(_g(chk, "name"))
        item["expression"] = expression
        out_checks.append(item)
    lines.extend(check_lines)
    lines.extend(default_lines)

    entity = {"name": fold(name), "schema": fold(schema)}
    if _g(node, "description"):
        entity["description"] = _g(node, "description")
    if col_entries:
        entity["columns"] = col_entries

    if pk_cols:
        cols = [fold(c) for c in pk_cols]
        pk_name = _key_name(pk, keep_names, fold)
        entity["primary_key"] = {"columns": cols, "name": pk_name} if pk_name is not None else cols

    uniques = []
    for uk in _g(node, "unique_keys") or []:
        if ("unique", _g(uk, "name")) in left_out:
            continue
        item = {}
        uk_name = _key_name(uk, keep_names, fold)
        if uk_name is not None:
            item["name"] = uk_name
        item["columns"] = [fold(c) for c in _g(uk, "columns") or []]
        uniques.append(item)
    if uniques:
        entity["unique_keys"] = uniques

    fks = []
    for fk in _g(node, "foreign_keys") or []:
        if ("foreign_key", _g(fk, "name")) in left_out:
            continue
        item = {}
        fk_name = _key_name(fk, keep_names, fold)
        if fk_name is not None:
            item["name"] = fk_name
        item["columns"] = [fold(c) for c in _g(fk, "columns") or []]
        target_id = _g(fk, "ref_unique_id")
        target = nodes.get(target_id)
        if target is not None:
            target_name = _g(target, "name")
        else:
            target_name = str(target_id).rsplit(".", 1)[-1]
        item["references"] = f"ref('{fold(target_name)}')"
        item["referenced_columns"] = [fold(c) for c in _g(fk, "referenced_columns") or []]
        on_delete = _g(fk, "on_delete", "no_action")
        if on_delete != "no_action":
            item["on_delete"] = on_delete
        on_update = _g(fk, "on_update", "no_action")
        if on_update != "no_action":
            item["on_update"] = on_update
        if fk_enforcement is not None:
            item["enforcement"] = fk_enforcement
        fks.append(item)
    if fks:
        entity["foreign_keys"] = fks

    if out_checks:
        entity["checks"] = out_checks

    indexes = []
    seen = []
    for ix in _g(node, "indexes") or []:
        ix_name = _g(ix, "name")
        if ("index", ix_name) in left_out:
            continue
        cols = [fold(c) for c in _g(ix, "columns") or []]
        item = {}
        if ix_name and (keep_index_names or cols in seen):
            item["name"] = fold(ix_name)
        seen.append(cols)
        item["columns"] = cols
        if _g(ix, "unique"):
            item["unique"] = True
        pg = _g(ix, "postgres")
        if pg:
            spec = {}
            method = _g(pg, "method")
            if method != "btree":
                spec["method"] = method
            opclass = list(_g(pg, "opclass") or [])
            if any(o is not None for o in opclass):
                spec["opclass"] = opclass
            if spec:
                item["postgres"] = spec
        indexes.append(item)
    if indexes:
        entity["indexes"] = indexes

    path = f"{fold(schema)}/{fold(name)}.yml"
    return path, entity, lines


def _tables(catalog):
    nodes = _g(catalog, "nodes") or {}
    for uid in sorted(nodes):
        node = nodes[uid]
        if _g(node, "resource_type") != "table":
            continue
        if _g(node, "name").lower() in _AUDIT_TABLES:
            continue
        if _g(_g(node, "meta") or {}, "case_clash"):
            continue
        yield node


# --------------------------------------------------------------------------
# public API


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True,
                   foreign_key_enforcement=None, keep_index_names=True,
                   adapter_type=None, repo_root=None):
    mc = _load(repo_root, "model-compiler", "model_compiler")
    fold = _folder(fold_case)
    nodes = _g(catalog, "nodes") or {}
    results = []
    for node in _tables(catalog):
        path, entity, _lines = _process(
            node, nodes, fold, keep_constraint_names, foreign_key_enforcement,
            keep_index_names, adapter_type, mc,
        )
        if entity is not None:
            results.append((node, path, entity))

    by_name = {}
    for node, _path, entity in results:
        by_name.setdefault(entity["name"], []).append(f"{_g(node, 'schema')}.{_g(node, 'name')}")
    clashes = [names for names in by_name.values() if len(names) > 1]
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: "
            + "; ".join(", ".join(names) for names in clashes)
        )
    return {path: _escape(_dump(entity)) for _node, path, entity in results}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = [(os.path.abspath(os.path.join(out_dir, rel)), text) for rel, text in files.items()]
    if not overwrite:
        existing = sorted(p for p, _text in targets if os.path.exists(p))
        if existing:
            raise ReverseEngineerError("files already exist: " + ", ".join(existing))
    for path, text in targets:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    return sorted(p for p, _text in targets)


def skipped_tables(catalog):
    nodes = _g(catalog, "nodes") or {}
    groups = set()
    for node in nodes.values():
        clash = _g(_g(node, "meta") or {}, "case_clash")
        if clash:
            groups.add(_CLASH_LINE.format(names=", ".join(clash)))
    return sorted(groups)


def skipped_objects(catalog, *, adapter_type=None, repo_root=None):
    mc = _load(repo_root, "model-compiler", "model_compiler")
    fold = _folder("preserve")
    nodes = _g(catalog, "nodes") or {}
    lines = []
    for node in _tables(catalog):
        lines.extend(_process(node, nodes, fold, True, None, True, adapter_type, mc)[2])
    platform = _g(catalog, "platform") or {}
    for view in _g(platform, "views") or []:
        kind = _g(view, "kind")
        if kind == "foreign table":
            reason = "dmt doesn't model foreign tables"
        else:
            reason = "dmt doesn't model views"
        lines.append(f"skipped {kind} {_g(view, 'schema')}.{_g(view, 'name')}: {reason}")
    return lines


def installed_extensions(catalog):
    platform = _g(catalog, "platform") or {}
    postgres = _g(platform, "postgres") or {}
    extensions = [e for e in _g(postgres, "extensions") or [] if _g(e, "name") != "plpgsql"]
    return [
        _EXTENSION_LINE.format(name=_g(e, "name"), schema=_g(e, "schema"))
        for e in sorted(extensions, key=lambda e: _g(e, "name"))
    ]
