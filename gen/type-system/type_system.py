"""dmt's platform-neutral logical type system.

Parses logical type text into a structured ``LogicalType``, renders its
canonical text, classifies type changes and decides foreign key type
compatibility.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Tuple

__all__ = [
    "LogicalType",
    "TypeParseError",
    "parse_type",
    "format_type",
    "classify_change",
    "fk_compatible",
]


class TypeParseError(ValueError):
    """Raised when a text is not a valid logical type."""


@dataclass(frozen=True)
class LogicalType:
    name: str
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    element: Optional["LogicalType"] = None
    fields: Optional[Tuple[Tuple[str, "LogicalType"], ...]] = None


_MAX_LENGTH = 16777216
_MAX_PRECISION = 38

_ALIASES = {
    "varchar": "string",
    "text": "string",
    "nvarchar": "string",
    "nchar": "char",
    "int": "integer",
    "int4": "integer",
    "int32": "integer",
    "int2": "smallint",
    "int16": "smallint",
    "int8": "bigint",
    "int64": "bigint",
    "long": "bigint",
    "numeric": "decimal",
    "number": "decimal",
    "float": "float64",
    "double": "float64",
    "float8": "float64",
    "real": "float32",
    "float4": "float32",
    "bool": "boolean",
    "datetime": "timestamp",
    "timestamp_ntz": "timestamp",
    "timestamptz": "timestamp_tz",
    "timestamp_ltz": "timestamp_tz",
    "bytes": "binary",
    "varbinary": "binary",
    "blob": "binary",
    "variant": "json",
    "jsonb": "json",
}

_SIMPLE = frozenset(
    {
        "smallint",
        "integer",
        "bigint",
        "float32",
        "float64",
        "boolean",
        "date",
        "time",
        "timestamp",
        "timestamp_tz",
        "json",
        "uuid",
        "geography",
    }
)

_TOKEN_RE = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|(\d+)|([(),<>:])|(\S))")


def _tokenize(text: str):
    tokens = []
    for m in _TOKEN_RE.finditer(text):
        ident, num, punct, bad = m.groups()
        if ident is not None:
            tokens.append(("id", ident))
        elif num is not None:
            tokens.append(("int", num))
        elif punct is not None:
            tokens.append(("p", punct))
        elif bad is not None:
            raise TypeParseError(f"invalid logical type: {text}")
    return tokens


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.tokens = _tokenize(text)
        self.pos = 0

    def fail(self):
        raise TypeParseError(f"invalid logical type: {self.text}")

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def accept(self, punct: str) -> bool:
        if self.peek() == ("p", punct):
            self.pos += 1
            return True
        return False

    def expect(self, punct: str) -> None:
        if not self.accept(punct):
            self.fail()

    def ident(self) -> str:
        tok = self.peek()
        if tok is None or tok[0] != "id":
            self.fail()
        self.pos += 1
        return tok[1]

    def integer(self, lo: int, hi: int) -> int:
        tok = self.peek()
        if tok is None or tok[0] != "int":
            self.fail()
        value = int(tok[1])
        if value < lo or value > hi:
            self.fail()
        self.pos += 1
        return value

    def parse(self) -> LogicalType:
        result = self.type_()
        if self.pos != len(self.tokens):
            self.fail()
        return result

    def type_(self) -> LogicalType:
        name = self.ident().lower()
        name = _ALIASES.get(name, name)
        if name in ("string", "binary", "char"):
            length = 1 if name == "char" else None
            if self.accept("("):
                length = self.integer(1, _MAX_LENGTH)
                self.expect(")")
            return LogicalType(name=name, length=length)
        if name == "decimal":
            precision, scale = _MAX_PRECISION, 0
            if self.accept("("):
                precision = self.integer(1, _MAX_PRECISION)
                if self.accept(","):
                    scale = self.integer(0, precision)
                self.expect(")")
            return LogicalType(name=name, precision=precision, scale=scale)
        if name == "array":
            self.expect("<")
            element = self.type_()
            self.expect(">")
            return LogicalType(name=name, element=element)
        if name == "struct":
            self.expect("<")
            fields = []
            seen = set()
            while True:
                field_name = self.ident()
                self.expect(":")
                field_type = self.type_()
                key = field_name.lower()
                if key in seen:
                    self.fail()
                seen.add(key)
                fields.append((field_name, field_type))
                if not self.accept(","):
                    break
            self.expect(">")
            return LogicalType(name=name, fields=tuple(fields))
        if name in _SIMPLE:
            return LogicalType(name=name)
        self.fail()


def parse_type(text: str) -> LogicalType:
    return _Parser(text).parse()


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


_STRING_FAMILY = frozenset({"string", "char"})
_INT_RANK = {"smallint": 0, "integer": 1, "bigint": 2}
_INT_DIGITS = {"smallint": 5, "integer": 10, "bigint": 19}
_FLOATS = frozenset({"float32", "float64"})
_EXACT_NUMERIC = frozenset({"smallint", "integer", "bigint", "decimal"})

_IDENTICAL = "identical"
_WIDENING = "widening"
_NARROWING = "narrowing"
_INCOMPATIBLE = "incompatible"


def classify_change(old: LogicalType, new: LogicalType) -> str:
    if old == new:
        return _IDENTICAL
    o, n = old.name, new.name

    # 1. Strings and binary.
    if o in _STRING_FAMILY and n in _STRING_FAMILY:
        if n == "string" and (
            new.length is None
            or (o == "char" and new.length >= old.length)
            or (o == "string" and old.length is not None and new.length > old.length)
        ):
            return _WIDENING
        return _NARROWING
    if o == "binary" and n == "binary":
        if old.length is not None and (new.length is None or new.length > old.length):
            return _WIDENING
        return _NARROWING

    # 2. Integers.
    if o in _INT_RANK and n in _INT_RANK:
        return _WIDENING if _INT_RANK[n] > _INT_RANK[o] else _NARROWING
    if o in _INT_RANK and n == "decimal":
        if new.precision - new.scale >= _INT_DIGITS[o]:
            return _WIDENING
        return _NARROWING

    # 3. Decimals.
    if o == "decimal" and n == "decimal":
        if new.scale >= old.scale and new.precision - new.scale >= old.precision - old.scale:
            return _WIDENING
        return _NARROWING
    if o == "decimal" and n in _INT_RANK:
        return _NARROWING

    # 4. Floats.
    if o == "float32" and n == "float64":
        return _WIDENING
    if o == "float64" and n == "float32":
        return _NARROWING
    if o in ("smallint", "integer") and n == "float64":
        return _WIDENING
    if (o in _EXACT_NUMERIC and n in _FLOATS) or (o in _FLOATS and n in _EXACT_NUMERIC):
        return _NARROWING

    # 5. Dates and timestamps.
    if o == "date" and n in ("timestamp", "timestamp_tz"):
        return _WIDENING
    if o == "timestamp" and n == "date":
        return _NARROWING
    if {o, n} == {"timestamp", "timestamp_tz"}:
        return _NARROWING

    # 6. uuid to string.
    if o == "uuid" and n == "string" and (new.length is None or new.length >= 36):
        return _WIDENING

    # 7. Arrays.
    if o == "array" and n == "array":
        return classify_change(old.element, new.element)

    # 8. Structs.
    if o == "struct" and n == "struct":
        new_fields = {name.lower(): ft for name, ft in new.fields}
        for name, ft in old.fields:
            nt = new_fields.get(name.lower())
            if nt is None or classify_change(ft, nt) in (_NARROWING, _INCOMPATIBLE):
                return _NARROWING
        return _WIDENING

    # 9. Everything else.
    return _INCOMPATIBLE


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
