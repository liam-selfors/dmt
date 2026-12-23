# hotdocs-criterion: sha256:70dc49247b7e529c3242fb91ded2c4cc57c81138fd93c66e33e82a8941101c15
"""AC-DBTX-004: every exported YAML file loads with yaml.safe_load and two
export calls with equal inputs give equal (byte-identical) results."""

import copy
import dataclasses
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any, Optional

import pytest

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    starts = []
    try:
        starts.append(Path(dbt_exporter.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p not in seen:
                seen.append(p)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for p in _candidate_roots():
        gens = [p] if p.name == "gen" else [p / "gen"]
        for g in gens:
            base = g / slug
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    path = _dependency_path(slug)
    if path is None:
        return None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    try:
        return load_module(str(path), module_name)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Fallback stand-ins mirroring the documented manifest-types data shapes,
# used only when the real manifest-types module cannot be located.
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class _Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclasses.dataclass
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dataclasses.field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclasses.dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


class _FallbackTypes:
    Check = _Check
    Column = _Column
    ForeignKey = _ForeignKey
    KeyConstraint = _KeyConstraint
    Node = _Node
    Manifest = _Manifest

    @staticmethod
    def new_metadata():
        return {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        }


class _FallbackDialect:
    """Stand-in for dialect-core's BaseDialect rendering the documented base types."""

    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    _SIMPLE = {
        "string": "VARCHAR",
        "smallint": "SMALLINT",
        "integer": "INTEGER",
        "bigint": "BIGINT",
        "float32": "REAL",
        "float64": "DOUBLE PRECISION",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "time": "TIME",
        "timestamp": "TIMESTAMP",
        "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
        "binary": "VARBINARY",
        "json": "JSON",
        "uuid": "UUID",
    }
    _PARAM = {"string": "VARCHAR", "char": "CHAR", "decimal": "DECIMAL", "binary": "VARBINARY"}

    def __init__(self, *, quoting=False):
        self.quoting = quoting

    def render_type(self, type_text):
        t = type_text.strip()
        if t in self._SIMPLE:
            return self._SIMPLE[t]
        m = re.match(r"^([a-z_]+)\((.*)\)$", t)
        if m and m.group(1) in self._PARAM:
            args = ",".join(a.strip() for a in m.group(2).split(","))
            return self._PARAM[m.group(1)] + "(" + args + ")"
        raise ValueError("unsupported type " + t)

    def quote_identifier(self, name):
        return name

    def string_literal(self, value):
        return "'" + value.replace("'", "''") + "'"

    def bind(self, manifest):
        return self


@pytest.fixture(scope="module")
def mt():
    mod = _dependency("manifest-types", "Manifest")
    if mod is None or not all(
        hasattr(mod, n) for n in ("Manifest", "Node", "Column", "KeyConstraint", "ForeignKey", "Check")
    ):
        return _FallbackTypes
    return mod


@pytest.fixture(scope="module")
def make_dialect():
    mod = _dependency("dialect-core", "BaseDialect")
    if mod is None or not hasattr(mod, "BaseDialect"):
        return _FallbackDialect
    return mod.BaseDialect


TRICKY = "Colon: here # hash 'single' \"double\" {brace} [bracket] & *star ! % @ `tick`\nsecond line"


def _new_metadata(mt):
    fn = getattr(mt, "new_metadata", None)
    if fn is None:
        return _FallbackTypes.new_metadata()
    return fn()


def _build_manifest(mt, variant):
    Column = mt.Column
    KeyConstraint = mt.KeyConstraint
    ForeignKey = mt.ForeignKey
    Check = mt.Check
    Node = mt.Node

    def entity(schema, name, columns, **kw):
        uid = "entity.shop." + name
        return uid, Node(
            unique_id=uid,
            resource_type="entity",
            package="shop",
            name=name,
            schema=schema,
            columns=columns,
            original_file_path="models/" + name + ".yml",
            **kw
        )

    nodes = {}

    uid, node = entity(
        "core",
        "customer",
        [
            Column(name="customer_id", type="bigint", nullable=False),
            Column(name="email", type="string(200)", nullable=False,
                   description=TRICKY, classification="pii"),
            Column(name="status", type="string(20)",
                   accepted_values=["active", "inactive", "yes", "no", "null", "1"]),
            Column(name="created_at", type="timestamp"),
        ],
        description=TRICKY if variant else "Customers",
        tags=["core", "pii"],
        owner="data-team",
        subject_area="sales: crm",
        primary_key=KeyConstraint(name="pk_customer", columns=["customer_id"]),
        unique_keys=[KeyConstraint(name="uq_customer_email", columns=["email"])],
        checks=[Check(name="ck_customer_1", expression="customer_id > 0")],
    )
    nodes[uid] = node

    uid, node = entity(
        "core",
        "region",
        [
            Column(name="country", type="char(2)", nullable=False),
            Column(name="code", type="string(10)", nullable=False),
            Column(name="label", type="string"),
        ],
        primary_key=KeyConstraint(name="pk_region", columns=["country", "code"]),
    )
    nodes[uid] = node

    uid, node = entity(
        "sales",
        "orders",
        [
            Column(name="order_id", type="bigint", nullable=False),
            Column(name="customer_id", type="bigint", nullable=False),
            Column(name="amount", type="decimal(12,2)", description="Amount in 'EUR': {net}"),
            Column(name="is_paid", type="boolean"),
            Column(name="ordered_on", type="date"),
        ],
        description="Orders",
        tags=["sales"],
        primary_key=KeyConstraint(name="pk_orders", columns=["order_id"]),
        unique_keys=[
            KeyConstraint(name="uq_orders_cust_date", columns=["customer_id", "ordered_on"])
        ],
        foreign_keys=[
            ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        checks=[Check(name="ck_orders_1", expression="amount >= 0")],
    )
    nodes[uid] = node

    if variant:
        uid, node = entity(
            "sales",
            "order_line",
            [
                Column(name="order_id", type="bigint", nullable=False),
                Column(name="line_no", type="integer", nullable=False),
                Column(name="qty", type="smallint", accepted_values=[1, 2, 3]),
                Column(name="price", type="float64"),
            ],
            primary_key=KeyConstraint(name="pk_order_line", columns=["order_id", "line_no"]),
            foreign_keys=[
                ForeignKey(
                    name="fk_order_line_orders",
                    columns=["order_id"],
                    ref_unique_id="entity.shop.orders",
                    referenced_columns=["order_id"],
                )
            ],
        )
        nodes[uid] = node

    return mt.Manifest(
        metadata=_new_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


@pytest.mark.parametrize("variant", [False, True])
@pytest.mark.parametrize("contracts", [False, True])
@pytest.mark.parametrize("dbt_utils", [True, False])
def test_ac_dbtx_004_yaml_loads_and_export_is_deterministic(mt, make_dialect, variant, contracts, dbt_utils):
    yaml = pytest.importorskip("yaml")

    manifest = _build_manifest(mt, variant)
    manifest_copy = copy.deepcopy(manifest)

    first = dbt_exporter.export(
        manifest, make_dialect(), contracts=contracts, dbt_utils=dbt_utils
    )
    second = dbt_exporter.export(
        manifest_copy, make_dialect(), contracts=contracts, dbt_utils=dbt_utils
    )

    assert isinstance(first, dict)
    assert isinstance(second, dict)

    # Both schemas are exported.
    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first

    yaml_paths = [p for p in first if p.endswith(".yml") or p.endswith(".yaml")]
    assert yaml_paths
    for path in yaml_paths:
        text = first[path]
        assert isinstance(text, str)
        loaded = yaml.safe_load(text)
        assert isinstance(loaded, dict), path
        assert loaded.get("version") == 2, path

    for path in [p for p in second if p.endswith(".yml") or p.endswith(".yaml")]:
        yaml.safe_load(second[path])

    # Both results are equal, file by file and byte for byte.
    assert sorted(first.keys()) == sorted(second.keys())
    for path in first:
        assert first[path].encode("utf-8") == second[path].encode("utf-8"), path
    assert first == second

    # The loaded sources keep the tricky text intact.
    core = yaml.safe_load(first["sources/core.yml"])
    tables = core["sources"][0]["tables"]
    customer = next(t for t in tables if t["name"] == "customer")
    email = next(c for c in customer["columns"] if c["name"] == "email")
    assert email["description"] == TRICKY