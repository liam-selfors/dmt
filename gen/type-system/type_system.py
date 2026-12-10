"""dmt's platform-neutral logical type system.

Parses logical type text into a structured ``LogicalType``, renders the
canonical text form, classifies type changes and decides foreign key
type compatibility.
"""

import re
from dataclasses import dataclass
from typing import Optional

__all__ = [
    "LogicalType",
    "TypeParseError",
    "parse_type",
    "format_type",
    "classify_change",
    "fk_compatible",
]


class TypeParseError(ValueError):
    """Raised when text is not a valid logical type."""


@dataclass(frozen=True)
class LogicalType:
    name: str
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    element: Optional["LogicalType"] = None
    fields: Optional[tuple] = None


_MAX_LENGTH = 16777216
_MAX_PRECISION = 38

_ALIASES = {
    "string": "string",
    "varchar": "string",
    "text": "string",
    "nvarchar": "string",
    "char": "char",
    "nchar": "char",
    "smallint": "smallint",
    "int2": "smallint",
    "int16": "smallint",
    "integer": "integer",
    "int": "integer",
    "int4": "integer",
    "int32": "integer",
    "bigint": "bigint",
    "int8": "bigint",
    "int64": "bigint",
    "long": "bigint",
    "decimal": "decimal",
    "numeric": "decimal",
    "number": "decimal",
    "float32": "float32",
    "real": "float32",
    "float4": "float32",
    "float64": "float64",
    "float": "float64",
    "double": "float64",
    "float8": "float64",
    "boolean": "boolean",
    "bool": "boolean",
    "date": "date",
    "time": "time",
    "timestamp": "timestamp",
    "datetime": "timestamp",
    "timestamp_ntz": "timestamp",
    "timestamp_tz": "timestamp_tz",
    "timestamptz": "timestamp_tz",
    "timestamp_ltz": "timestamp_tz",
    "binary": "binary",
    "bytes": "binary",
    "varbinary": "binary",
    "blob": "binary",
    "json": "json",
    "variant": "json",
    "jsonb": "json",
    "uuid": "uuid",
    "geography": "geography",
    "array": "array",
    "struct": "struct",
}

_TOKEN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)|(\d+)|([(),<>:])|(\S)")


class _Parser:
    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.tokens = []
        for m in _TOKEN_RE.finditer(text):
            ident, num, punct, bad = m.groups()
            if bad is not None:
                self.fail()
            if ident is not None:
                self.tokens.append(("id", ident))
            elif num is not None:
                self.tokens.append(("num", int(num)))
            else:
                self.tokens.append((punct, punct))

    def fail(self):
        raise TypeParseError(f"invalid logical type: {self.text}")

    def peek_kind(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos][0]
        return None

    def take(self, kind):
        if self.peek_kind() != kind:
            self.fail()
        value = self.tokens[self.pos][1]
        self.pos += 1
        return value

    def params(self):
        if self.peek_kind() != "(":
            return None
        self.take("(")
        values = [self.take("num")]
        while self.peek_kind() == ",":
            self.take(",")
            values.append(self.take("num"))
        self.take(")")
        return values

    def length(self, params):
        if params is None:
            return None
        if len(params) != 1 or not 1 <= params[0] <= _MAX_LENGTH:
            self.fail()
        return params[0]

    def parse_type(self):
        name = _ALIASES.get(self.take("id").lower())
        if name is None:
            self.fail()
        if name in ("string", "binary"):
            return LogicalType(name=name, length=self.length(self.params()))
        if name == "char":
            params = self.params()
            length = 1 if params is None else self.length(params)
            return LogicalType(name=name, length=length)
        if name == "decimal":
            params = self.params()
            if params is None:
                params = [_MAX_PRECISION, 0]
            elif len(params) == 1:
                params = [params[0], 0]
            if len(params) != 2:
                self.fail()
            precision, scale = params
            if not 1 <= precision <= _MAX_PRECISION or not 0 <= scale <= precision:
                self.fail()
            return LogicalType(name=name, precision=precision, scale=scale)
        if name == "array":
            self.take("<")
            element = self.parse_type()
            self.take(">")
            return LogicalType(name=name, element=element)
        if name == "struct":
            self.take("<")
            fields = []
            seen = set()
            while True:
                field_name = self.take("id")
                self.take(":")
                field_type = self.parse_type()
                if field_name.lower() in seen:
                    self.fail()
                seen.add(field_name.lower())
                fields.append((field_name, field_type))
                if self.peek_kind() != ",":
                    break
                self.take(",")
            self.take(">")
            return LogicalType(name=name, fields=tuple(fields))
        return LogicalType(name=name)


def parse_type(text: str) -> LogicalType:
    parser = _Parser(text)
    result = parser.parse_type()
    if parser.pos != len(parser.tokens):
        parser.fail()
    return result


def format_type(t: LogicalType) -> str:
    if t.name == "decimal":
        return f"decimal({t.precision},{t.scale})"
    if t.name == "array":
        return f"array<{format_type(t.element)}>"
    if t.name == "struct":
        inner = ",".join(f"{n}:{format_type(ft)}" for n, ft in t.fields)
        return f"struct<{inner}>"
    if t.length is not None:
        return f"{t.name}({t.length})"
    return t.name


_STRINGS = ("string", "char")
_INT_RANK = {"smallint": 0, "integer": 1, "bigint": 2}
_INT_DIGITS = {"smallint": 5, "integer": 10, "bigint": 19}
_FLOATS = ("float32", "float64")
_NUMERIC = ("smallint", "integer", "bigint", "decimal")

_TEMPORAL = {
    ("date", "timestamp"): "widening",
    ("date", "timestamp_tz"): "widening",
    ("timestamp", "date"): "narrowing",
    ("timestamp", "timestamp_tz"): "narrowing",
    ("timestamp_tz", "timestamp"): "narrowing",
}


def _widen(flag):
    return "widening" if flag else "narrowing"


def _length_grows(old, new):
    return new.length is None or (
        old.length is not None and new.length >= old.length
    )


def classify_change(old: LogicalType, new: LogicalType) -> str:
    if old == new:
        return "identical"
    o, n = old.name, new.name
    # 1. strings and binary
    if o in _STRINGS and n in _STRINGS:
        return _widen(n == "string" and _length_grows(old, new))
    if o == n == "binary":
        return _widen(_length_grows(old, new))
    # 2. integers
    if o in _INT_RANK and n in _INT_RANK:
        return _widen(_INT_RANK[n] > _INT_RANK[o])
    if o in _INT_RANK and n == "decimal":
        return _widen(new.precision - new.scale >= _INT_DIGITS[o])
    # 3. decimals
    if o == n == "decimal":
        return _widen(
            new.scale >= old.scale
            and new.precision - new.scale >= old.precision - old.scale
        )
    if o == "decimal" and n in _INT_RANK:
        return "narrowing"
    # 4. floats
    if o in _FLOATS and n in _FLOATS:
        return _widen(n == "float64")
    if (o in _NUMERIC and n in _FLOATS) or (o in _FLOATS and n in _NUMERIC):
        return _widen(o in ("smallint", "integer") and n == "float64")
    # 5. temporal
    if (o, n) in _TEMPORAL:
        return _TEMPORAL[(o, n)]
    # 6. uuid
    if o == "uuid" and n == "string" and (new.length is None or new.length >= 36):
        return "widening"
    # 7. arrays
    if o == n == "array":
        return classify_change(old.element, new.element)
    # 8. structs
    if o == n == "struct":
        new_fields = {name.lower(): ft for name, ft in new.fields}
        for name, old_ft in old.fields:
            new_ft = new_fields.get(name.lower())
            if new_ft is None or classify_change(old_ft, new_ft) in (
                "narrowing",
                "incompatible",
            ):
                return "narrowing"
        return "widening"
    # 9. anything else
    return "incompatible"


def fk_compatible(child: LogicalType, parent: LogicalType) -> bool:
    c, p = child.name, parent.name
    return (
        child == parent
        or (c in _INT_RANK and p in _INT_RANK)
        or (c in _STRINGS and p in _STRINGS)
        or (c == p == "decimal" and child.scale == parent.scale)
        or c == p == "binary"
    )
