"""dmt platform-neutral logical type system."""

import re
from dataclasses import dataclass
from typing import Optional, Tuple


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


_MAX_LENGTH = 16777216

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

_TOKEN_RE = re.compile(r"\s*(?:([A-Za-z_][A-Za-z0-9_]*)|(\d+)|([()<>,:]))")
_WS_RE = re.compile(r"\s*")


class _Parser:
    def __init__(self, text):
        self.text = text
        self.tokens = self._tokenize(text)
        self.pos = 0

    def fail(self, reason):
        raise TypeParseError("invalid type '%s': %s" % (self.text, reason))

    def _tokenize(self, text):
        tokens = []
        i = 0
        n = len(text)
        while True:
            i = _WS_RE.match(text, i).end()
            if i >= n:
                break
            m = _TOKEN_RE.match(text, i)
            if m is None:
                self.fail("unexpected character %r" % text[i])
            if m.group(1) is not None:
                tokens.append(("ident", m.group(1)))
            elif m.group(2) is not None:
                tokens.append(("int", int(m.group(2))))
            else:
                tokens.append(("punct", m.group(3)))
            i = m.end()
        return tokens

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def next(self):
        tok = self.peek()
        if tok is None:
            self.fail("unexpected end of text")
        self.pos += 1
        return tok

    def expect_punct(self, ch):
        tok = self.next()
        if tok != ("punct", ch):
            self.fail("expected %r" % ch)

    def expect_int(self):
        tok = self.next()
        if tok[0] != "int":
            self.fail("expected an integer")
        return tok[1]

    def at_punct(self, ch):
        return self.peek() == ("punct", ch)

    def parse_length(self):
        self.expect_punct("(")
        n = self.expect_int()
        self.expect_punct(")")
        if n < 1 or n > _MAX_LENGTH:
            self.fail("length %d out of range" % n)
        return n

    def parse_type(self):
        tok = self.next()
        if tok[0] != "ident":
            self.fail("expected a type name")
        name = _ALIASES.get(tok[1].lower())
        if name is None:
            self.fail("unknown type name %r" % tok[1])

        if name in ("string", "binary"):
            length = self.parse_length() if self.at_punct("(") else None
            return LogicalType(name=name, length=length)
        if name == "char":
            length = self.parse_length() if self.at_punct("(") else 1
            return LogicalType(name=name, length=length)
        if name == "decimal":
            precision, scale = 38, 0
            if self.at_punct("("):
                self.next()
                precision = self.expect_int()
                scale = 0
                if self.at_punct(","):
                    self.next()
                    scale = self.expect_int()
                self.expect_punct(")")
                if precision < 1 or precision > 38:
                    self.fail("precision %d out of range" % precision)
                if scale > precision:
                    self.fail("scale %d out of range" % scale)
            return LogicalType(name=name, precision=precision, scale=scale)
        if name == "array":
            self.expect_punct("<")
            element = self.parse_type()
            self.expect_punct(">")
            return LogicalType(name=name, element=element)
        if name == "struct":
            self.expect_punct("<")
            fields = []
            seen = set()
            while True:
                ftok = self.next()
                if ftok[0] != "ident":
                    self.fail("expected a field name")
                fname = ftok[1]
                key = fname.lower()
                if key in seen:
                    self.fail("duplicate struct field %r" % fname)
                seen.add(key)
                self.expect_punct(":")
                fields.append((fname, self.parse_type()))
                if self.at_punct(","):
                    self.next()
                    continue
                break
            self.expect_punct(">")
            return LogicalType(name=name, fields=tuple(fields))
        if self.at_punct("("):
            self.fail("type %r takes no parameters" % name)
        return LogicalType(name=name)


def parse_type(text: str) -> LogicalType:
    parser = _Parser(text)
    result = parser.parse_type()
    if parser.peek() is not None:
        parser.fail("trailing text")
    return result


def format_type(t: LogicalType) -> str:
    name = t.name
    if name in ("string", "char", "binary"):
        if t.length is None:
            return name
        return "%s(%d)" % (name, t.length)
    if name == "decimal":
        return "decimal(%d,%d)" % (t.precision, t.scale)
    if name == "array":
        return "array<%s>" % format_type(t.element)
    if name == "struct":
        return "struct<%s>" % ",".join(
            "%s:%s" % (fname, format_type(ftype)) for fname, ftype in t.fields
        )
    return name


_STRING_FAMILY = ("string", "char")
_INT_RANK = {"smallint": 0, "integer": 1, "bigint": 2}
_INT_DIGITS = {"smallint": 5, "integer": 10, "bigint": 19}
_FLOATS = ("float32", "float64")


def classify_change(old: LogicalType, new: LogicalType) -> str:
    if old == new:
        return "identical"
    o, n = old.name, new.name

    # 1. Strings and binary.
    if o in _STRING_FAMILY and n in _STRING_FAMILY:
        if o == "char" and n == "string":
            if new.length is None or new.length >= old.length:
                return "widening"
        elif o == "string" and n == "string":
            if old.length is not None and (new.length is None or new.length > old.length):
                return "widening"
        return "narrowing"
    if o == "binary" and n == "binary":
        if old.length is not None and (new.length is None or new.length > old.length):
            return "widening"
        return "narrowing"

    # 2. Integers.
    if o in _INT_RANK and n in _INT_RANK:
        return "widening" if _INT_RANK[n] > _INT_RANK[o] else "narrowing"
    if o in _INT_RANK and n == "decimal":
        if new.precision - new.scale >= _INT_DIGITS[o]:
            return "widening"
        return "narrowing"

    # 3. Decimals.
    if o == "decimal" and n == "decimal":
        if new.scale >= old.scale and new.precision - new.scale >= old.precision - old.scale:
            return "widening"
        return "narrowing"
    if o == "decimal" and n in _INT_RANK:
        return "narrowing"

    # 4. Floats.
    if o == "float32" and n == "float64":
        return "widening"
    if o == "float64" and n == "float32":
        return "narrowing"
    if o in ("smallint", "integer") and n == "float64":
        return "widening"
    exact = ("decimal",) + tuple(_INT_RANK)
    if (o in exact and n in _FLOATS) or (o in _FLOATS and n in exact):
        return "narrowing"

    # 5. Dates and timestamps.
    if o == "date" and n in ("timestamp", "timestamp_tz"):
        return "widening"
    if o == "timestamp" and n == "date":
        return "narrowing"
    if (o, n) in (("timestamp", "timestamp_tz"), ("timestamp_tz", "timestamp")):
        return "narrowing"

    # 6. uuid to string.
    if o == "uuid" and n == "string" and (new.length is None or new.length >= 36):
        return "widening"

    # 7. Arrays.
    if o == "array" and n == "array":
        return classify_change(old.element, new.element)

    # 8. Structs.
    if o == "struct" and n == "struct":
        new_fields = {fname.lower(): ftype for fname, ftype in new.fields}
        for fname, ftype in old.fields:
            target = new_fields.get(fname.lower())
            if target is None:
                return "narrowing"
            if classify_change(ftype, target) in ("narrowing", "incompatible"):
                return "narrowing"
        return "widening"

    # 9. Anything else.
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
    if c == "binary" and p == "binary":
        return True
    return False
