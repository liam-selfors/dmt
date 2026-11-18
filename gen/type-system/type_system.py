"""dmt's platform-neutral logical type system."""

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
    """Raised when type text is not a valid logical type."""


@dataclass(frozen=True)
class LogicalType:
    name: str
    length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    element: Optional["LogicalType"] = None
    fields: Optional[Tuple[Tuple[str, "LogicalType"], ...]] = None


_SIMPLE = {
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
    "json": "json",
    "variant": "json",
    "jsonb": "json",
    "uuid": "uuid",
    "geography": "geography",
}

_LENGTHED = {
    "string": "string",
    "varchar": "string",
    "text": "string",
    "nvarchar": "string",
    "char": "char",
    "nchar": "char",
    "binary": "binary",
    "bytes": "binary",
    "varbinary": "binary",
    "blob": "binary",
}

_DECIMAL = {"decimal", "numeric", "number"}

_MAX_LENGTH = 16777216

_TOKEN = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|(\d+)|(\S))")


class _Parser:
    def __init__(self, text):
        self.text = text
        self.tokens = []
        for m in _TOKEN.finditer(text):
            ident, num, punct = m.groups()
            if ident is not None:
                self.tokens.append(("id", ident))
            elif num is not None:
                self.tokens.append(("int", int(num)))
            elif punct in "()<>,:":
                self.tokens.append(("p", punct))
            else:
                self.fail()
        self.pos = 0

    def fail(self):
        raise TypeParseError(f"invalid logical type: {self.text!r}")

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return (None, None)

    def take(self, kind, value=None):
        tok = self.peek()
        if tok[0] != kind or (value is not None and tok[1] != value):
            self.fail()
        self.pos += 1
        return tok[1]

    def at(self, punct):
        return self.peek() == ("p", punct)

    def parse_length(self):
        self.take("p", "(")
        n = self.take("int")
        self.take("p", ")")
        if not 1 <= n <= _MAX_LENGTH:
            self.fail()
        return n

    def parse(self):
        key = self.take("id").lower()
        if key in _SIMPLE:
            return LogicalType(name=_SIMPLE[key])
        if key in _LENGTHED:
            name = _LENGTHED[key]
            length = self.parse_length() if self.at("(") else None
            if name == "char" and length is None:
                length = 1
            return LogicalType(name=name, length=length)
        if key in _DECIMAL:
            precision, scale = 38, 0
            if self.at("("):
                self.take("p", "(")
                precision = self.take("int")
                if self.at(","):
                    self.take("p", ",")
                    scale = self.take("int")
                self.take("p", ")")
                if not (1 <= precision <= 38 and scale <= precision):
                    self.fail()
            return LogicalType(name="decimal", precision=precision, scale=scale)
        if key == "array":
            self.take("p", "<")
            element = self.parse()
            self.take("p", ">")
            return LogicalType(name="array", element=element)
        if key == "struct":
            self.take("p", "<")
            fields = []
            seen = set()
            while True:
                fname = self.take("id")
                if fname.lower() in seen:
                    self.fail()
                seen.add(fname.lower())
                self.take("p", ":")
                fields.append((fname, self.parse()))
                if not self.at(","):
                    break
                self.take("p", ",")
            self.take("p", ">")
            return LogicalType(name="struct", fields=tuple(fields))
        self.fail()


def parse_type(text: str) -> LogicalType:
    parser = _Parser(text)
    result = parser.parse()
    if parser.pos != len(parser.tokens):
        parser.fail()
    return result


def format_type(t: LogicalType) -> str:
    if t.length is not None:
        return f"{t.name}({t.length})"
    if t.name == "decimal":
        return f"decimal({t.precision},{t.scale})"
    if t.name == "array":
        return f"array<{format_type(t.element)}>"
    if t.name == "struct":
        inner = ",".join(f"{n}:{format_type(ft)}" for n, ft in t.fields)
        return f"struct<{inner}>"
    return t.name


_STRINGS = {"char", "string"}
_INT_RANK = {"smallint": 0, "integer": 1, "bigint": 2}
_INT_DIGITS = {"smallint": 5, "integer": 10, "bigint": 19}
_FLOATS = {"float32", "float64"}

_WIDENING = "widening"
_NARROWING = "narrowing"
_INCOMPATIBLE = "incompatible"


def _verdict(widens):
    return _WIDENING if widens else _NARROWING


def classify_change(old: LogicalType, new: LogicalType) -> str:
    if old == new:
        return "identical"
    o, n = old.name, new.name

    # 1. Strings and binary.
    if o in _STRINGS and n in _STRINGS:
        if n == "string" and o == "char":
            return _verdict(new.length is None or new.length >= old.length)
        if n == "string" and old.length is not None:
            return _verdict(new.length is None or new.length > old.length)
        return _NARROWING
    if o == "binary" and n == "binary":
        return _verdict(
            old.length is not None
            and (new.length is None or new.length > old.length)
        )

    # 2. Integers.
    if o in _INT_RANK and n in _INT_RANK:
        return _verdict(_INT_RANK[n] > _INT_RANK[o])
    if o in _INT_RANK and n == "decimal":
        return _verdict(new.precision - new.scale >= _INT_DIGITS[o])

    # 3. Decimals.
    if o == "decimal" and n == "decimal":
        return _verdict(
            new.scale >= old.scale
            and new.precision - new.scale >= old.precision - old.scale
        )
    if o == "decimal" and n in _INT_RANK:
        return _NARROWING

    # 4. Floats.
    if o == "float32" and n == "float64":
        return _WIDENING
    if o == "float64" and n == "float32":
        return _NARROWING
    if o in ("smallint", "integer") and n == "float64":
        return _WIDENING
    numeric = set(_INT_RANK) | {"decimal"}
    if (o in numeric and n in _FLOATS) or (o in _FLOATS and n in numeric):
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
        new_fields = {fname.lower(): ftype for fname, ftype in new.fields}
        for fname, ftype in old.fields:
            target = new_fields.get(fname.lower())
            if target is None:
                return _NARROWING
            if classify_change(ftype, target) in (_NARROWING, _INCOMPATIBLE):
                return _NARROWING
        return _WIDENING

    # 9. Anything else.
    return _INCOMPATIBLE


def fk_compatible(child: LogicalType, parent: LogicalType) -> bool:
    if child == parent:
        return True
    c, p = child.name, parent.name
    if c in _INT_RANK and p in _INT_RANK:
        return True
    if c in _STRINGS and p in _STRINGS:
        return True
    if c == "decimal" and p == "decimal":
        return child.scale == parent.scale
    return c == "binary" and p == "binary"
