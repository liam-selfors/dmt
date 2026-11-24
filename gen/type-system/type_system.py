"""dmt's platform-neutral logical type system."""

import re
from dataclasses import dataclass
from typing import Optional, Tuple


class TypeParseError(ValueError):
    """Raised when text is not a valid logical type."""


@dataclass(frozen=True)
class LogicalType:
    name: str
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    element: Optional["LogicalType"] = None
    fields: Optional[Tuple[Tuple[str, "LogicalType"], ...]] = None


_MAX_LENGTH = 16777216

# alias (lowercase) -> (canonical name, parameter kind)
_NAMES = {}


def _register(canon, kind, *aliases):
    for alias in (canon,) + aliases:
        _NAMES[alias] = (canon, kind)


_register("string", "len", "varchar", "text", "nvarchar")
_register("char", "char", "nchar")
_register("smallint", "plain", "int2", "int16")
_register("integer", "plain", "int", "int4", "int32")
_register("bigint", "plain", "int8", "int64", "long")
_register("decimal", "decimal", "numeric", "number")
_register("float64", "plain", "float", "double", "float8")
_register("float32", "plain", "real", "float4")
_register("boolean", "plain", "bool")
_register("date", "plain")
_register("time", "plain")
_register("timestamp", "plain", "datetime", "timestamp_ntz")
_register("timestamp_tz", "plain", "timestamptz", "timestamp_ltz")
_register("binary", "len", "bytes", "varbinary", "blob")
_register("json", "plain", "variant", "jsonb")
_register("uuid", "plain")
_register("geography", "plain")
_register("array", "array")
_register("struct", "struct")

_TOKEN_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)|(\d+)|([()<>,:])|(\s+)|(.)", re.DOTALL
)


class _Parser:
    def __init__(self, text):
        self.text = text
        self.tokens = []
        for m in _TOKEN_RE.finditer(text):
            ident, num, punct, _space, bad = m.groups()
            if ident is not None:
                self.tokens.append(("id", ident))
            elif num is not None:
                self.tokens.append(("num", num))
            elif punct is not None:
                self.tokens.append(("p", punct))
            elif bad is not None:
                self.fail()
        self.pos = 0

    def fail(self):
        raise TypeParseError(f"invalid logical type: '{self.text}'")

    def peek_punct(self, ch):
        return self.pos < len(self.tokens) and self.tokens[self.pos] == ("p", ch)

    def next(self, kind):
        if self.pos >= len(self.tokens) or self.tokens[self.pos][0] != kind:
            self.fail()
        value = self.tokens[self.pos][1]
        self.pos += 1
        return value

    def expect(self, ch):
        if not self.peek_punct(ch):
            self.fail()
        self.pos += 1

    def number(self):
        return int(self.next("num"))

    def length(self):
        self.expect("(")
        n = self.number()
        self.expect(")")
        if not 1 <= n <= _MAX_LENGTH:
            self.fail()
        return n

    def parse(self):
        word = self.next("id").lower()
        entry = _NAMES.get(word)
        if entry is None:
            self.fail()
        canon, kind = entry
        if kind == "plain":
            return LogicalType(name=canon)
        if kind == "len":
            n = self.length() if self.peek_punct("(") else None
            return LogicalType(name=canon, length=n)
        if kind == "char":
            n = self.length() if self.peek_punct("(") else 1
            return LogicalType(name=canon, length=n)
        if kind == "decimal":
            p, s = 38, 0
            if self.peek_punct("("):
                self.pos += 1
                p = self.number()
                if self.peek_punct(","):
                    self.pos += 1
                    s = self.number()
                self.expect(")")
            if not (1 <= p <= 38 and 0 <= s <= p):
                self.fail()
            return LogicalType(name=canon, precision=p, scale=s)
        if kind == "array":
            self.expect("<")
            element = self.parse()
            self.expect(">")
            return LogicalType(name=canon, element=element)
        # struct
        self.expect("<")
        fields = []
        seen = set()
        while True:
            fname = self.next("id")
            key = fname.lower()
            if key in seen:
                self.fail()
            seen.add(key)
            self.expect(":")
            fields.append((fname, self.parse()))
            if self.peek_punct(","):
                self.pos += 1
                continue
            self.expect(">")
            break
        return LogicalType(name=canon, fields=tuple(fields))


def parse_type(text: str) -> LogicalType:
    parser = _Parser(text)
    result = parser.parse()
    if parser.pos != len(parser.tokens):
        parser.fail()
    return result


def format_type(t: LogicalType) -> str:
    name = t.name
    if name == "decimal":
        return f"decimal({t.precision},{t.scale})"
    if name == "array":
        return f"array<{format_type(t.element)}>"
    if name == "struct":
        inner = ",".join(f"{n}:{format_type(ft)}" for n, ft in t.fields)
        return f"struct<{inner}>"
    if t.length is not None:
        return f"{name}({t.length})"
    return name


_STRING_FAMILY = ("string", "char")
_INT_RANK = {"smallint": 0, "integer": 1, "bigint": 2}
_INT_DIGITS = {"smallint": 5, "integer": 10, "bigint": 19}
_FLOATS = ("float32", "float64")


def classify_change(old: LogicalType, new: LogicalType) -> str:
    if old == new:
        return "identical"
    o, n = old.name, new.name

    # 1. strings and binary
    if o in _STRING_FAMILY and n in _STRING_FAMILY:
        if n == "string" and new.length is None:
            return "widening" if old.length is not None else "narrowing"
        if o == "char" and n == "string":
            return "widening" if new.length >= old.length else "narrowing"
        if o == "string" and n == "string" and old.length is not None:
            return "widening" if new.length > old.length else "narrowing"
        return "narrowing"
    if o == "binary" and n == "binary":
        if old.length is not None and (
            new.length is None or new.length > old.length
        ):
            return "widening"
        return "narrowing"

    # 2. integers
    if o in _INT_RANK and n in _INT_RANK:
        return "widening" if _INT_RANK[n] > _INT_RANK[o] else "narrowing"
    if o in _INT_RANK and n == "decimal":
        if new.precision - new.scale >= _INT_DIGITS[o]:
            return "widening"
        return "narrowing"

    # 3. decimals
    if o == "decimal" and n == "decimal":
        if new.scale >= old.scale and (
            new.precision - new.scale >= old.precision - old.scale
        ):
            return "widening"
        return "narrowing"
    if o == "decimal" and n in _INT_RANK:
        return "narrowing"

    # 4. floats
    if o == "float32" and n == "float64":
        return "widening"
    if o == "float64" and n == "float32":
        return "narrowing"
    if o in ("smallint", "integer") and n == "float64":
        return "widening"
    numeric = ("decimal",) + tuple(_INT_RANK)
    if (o in numeric and n in _FLOATS) or (o in _FLOATS and n in numeric):
        return "narrowing"

    # 5. dates and timestamps
    if o == "date" and n in ("timestamp", "timestamp_tz"):
        return "widening"
    if o == "timestamp" and n == "date":
        return "narrowing"
    if {o, n} == {"timestamp", "timestamp_tz"}:
        return "narrowing"

    # 6. uuid
    if o == "uuid" and n == "string" and (
        new.length is None or new.length >= 36
    ):
        return "widening"

    # 7. arrays
    if o == "array" and n == "array":
        return classify_change(old.element, new.element)

    # 8. structs
    if o == "struct" and n == "struct":
        new_fields = {fname.lower(): ft for fname, ft in new.fields}
        for fname, ft in old.fields:
            key = fname.lower()
            if key not in new_fields:
                return "narrowing"
            if classify_change(ft, new_fields[key]) in (
                "narrowing",
                "incompatible",
            ):
                return "narrowing"
        return "widening"

    # 9.
    return "incompatible"


def fk_compatible(child: LogicalType, parent: LogicalType) -> bool:
    if child == parent:
        return True
    c, p = child.name, parent.name
    if c in _INT_RANK and p in _INT_RANK:
        return True
    if c in _STRING_FAMILY and p in _STRING_FAMILY:
        return True
    if c == "decimal" and p == "decimal":
        return child.scale == parent.scale
    return c == "binary" and p == "binary"
