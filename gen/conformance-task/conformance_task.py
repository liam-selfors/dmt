"""dmt conformance: prove dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import sys
import uuid

USAGE = "usage: dmt conformance [common] [--keep]"

PACKAGE = "dmt_conformance"
FK_NAME = "fk_cf_order_cf_customer"
CUSTOMER_ID = "entity.%s.cf_customer" % PACKAGE
ORDER_ID = "entity.%s.cf_order" % PACKAGE
NOTE_ID = "entity.%s.cf_note" % PACKAGE

CHECKS = ["deploy", "introspect", "idempotent", "valid_rows", "orphan",
          "integrity_tests", "cleanup"]


# ---------------------------------------------------------------- loading

def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------- reference model

def _reference_manifest(schema, project_name, target_name, adapter_type, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)

    customer = mt.Node(
        unique_id=CUSTOMER_ID, resource_type="entity", package=PACKAGE,
        name="cf_customer", schema=schema, description="Conformance customers",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, identity=True),
            mt.Column(name="email", type="string(320)", nullable=False),
            mt.Column(name="status", type="string(10)", default="'new'"),
            mt.Column(name="created_at", type="timestamp_tz"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_customer", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_cf_customer_email", columns=["email"])],
    )
    order = mt.Node(
        unique_id=ORDER_ID, resource_type="entity", package=PACKAGE,
        name="cf_order", schema=schema,
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(12,2)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_order", columns=["id"]),
        foreign_keys=[mt.ForeignKey(name=FK_NAME, columns=["customer_id"],
                                    ref_unique_id=CUSTOMER_ID,
                                    referenced_columns=["id"])],
        checks=[mt.Check(name="ck_cf_order_1", expression="amount >= 0")],
        indexes=[mt.Index(name="ix_cf_order_customer_id", columns=["customer_id"])],
    )
    note = mt.Node(
        unique_id=NOTE_ID, resource_type="entity", package=PACKAGE,
        name="cf_note", schema=schema,
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="body", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_note", columns=["id"]),
    )
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name=project_name,
        target_name=target_name, adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CUSTOMER_ID: customer, ORDER_ID: order, NOTE_ID: note},
    )


def reference_manifest(schema, project_name, target_name, adapter_type):
    return _reference_manifest(schema, project_name, target_name, adapter_type, None)


# ------------------------------------------------------------------ parsing

class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


# --------------------------------------------------------------------- main

def main(argv, *, repo_root=None):
    if not argv or argv[0] != "conformance":
        print(USAGE, file=sys.stderr)
        return 3

    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _Parser(prog="dmt conformance", add_help=False, allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    parser.add_argument("--keep", action="store_true")
    try:
        args = parser.parse_args(list(argv[1:]))
    except _UsageError:
        print(USAGE, file=sys.stderr)
        return 3

    try:
        ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 3

    project = _get(ctx, "project")
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    adapter_type = _get(target, "type")
    target_name = _get(target, "target_name")

    connectors = _load("connectors", "connectors", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    planner = _load("migration-planner", "migration_planner", repo_root)
    deployer = _load("deploy-executor", "deploy_executor", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    itests = _load("integrity-tests", "integrity_tests", repo_root)

    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        print(str(exc), file=sys.stderr)
        return 4

    schema = "dmt_conformance_" + uuid.uuid4().hex[:8]
    manifest = _reference_manifest(schema, _get(project, "name"), target_name,
                                   adapter_type, repo_root)
    nodes = manifest.nodes
    state = {}

    for statement in dialect.create_schema(schema):
        conn.execute(statement)

    def check_deploy():
        empty = mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                            target_name=target_name, adapter_type=adapter_type)
        first = planner.plan(manifest, empty, dialect, previous=None, repo_root=repo_root)
        state["plan"] = first
        result = deployer.apply(first, conn, dialect, manifest=manifest,
                                audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return []
        for step in _get(result, "steps") or []:
            if _get(step, "status") == "error":
                return [_get(step, "message")]
        return ["apply status %s" % status]

    def check_introspect():
        catalog = introspector.introspect(conn, dialect, [schema], repo_root=repo_root)
        state["catalog"] = catalog
        tables = {}
        for table in (_get(catalog, "nodes") or {}).values():
            key = (str(_get(table, "schema")).lower(), str(_get(table, "name")).lower())
            tables[key] = table
        problems = []
        for node in nodes.values():
            table = tables.get((schema.lower(), node.name.lower()))
            if table is None:
                problems.append("%s missing from the catalog" % node.name)
                continue
            present = {str(_get(c, "name")).lower() for c in _get(table, "columns") or []}
            missing = [c.name for c in node.columns if c.name.lower() not in present]
            if missing:
                problems.append("%s missing columns %s" % (node.name, ", ".join(missing)))
        return problems

    def check_idempotent():
        second = planner.plan(manifest, state["catalog"], dialect, previous=manifest,
                              repo_root=repo_root)
        steps = _get(second, "steps") or []
        if not steps:
            return []
        return ["second plan has %d steps: %s"
                % (len(steps), "; ".join(_get(s, "description") for s in steps))]

    def check_valid_rows():
        conn.execute("INSERT INTO %s (id, email) VALUES (?, ?)"
                     % dialect.relation(nodes[CUSTOMER_ID]),
                     [1, "conformance@example.com"])
        conn.execute("INSERT INTO %s (id, customer_id, amount) VALUES (?, ?, ?)"
                     % dialect.relation(nodes[ORDER_ID]), [1, 1, 10])
        return []

    def run_tests():
        modes = _get(state["plan"], "enforcement") or {}
        tests = itests.build_tests(manifest, modes, dialect, repo_root=repo_root)
        run = itests.run_tests(tests, conn, dialect)
        return _get(run, "results") or []

    def check_orphan():
        modes = _get(state["plan"], "enforcement") or {}
        mode = _get(_get(modes, ORDER_ID) or {}, FK_NAME)
        sql = ("INSERT INTO %s (id, customer_id, amount) VALUES (?, ?, ?)"
               % dialect.relation(nodes[ORDER_ID]))
        params = [2, 999999, 5]
        if mode == "native":
            try:
                conn.execute(sql, params)
            except Exception:
                return []
            return ["orphan row accepted although %s is native" % FK_NAME]
        conn.execute(sql, params)
        for result in run_tests():
            if _get(result, "constraint") == FK_NAME and _get(result, "status") == "fail":
                return []
        return ["the integrity test of %s did not report the orphan" % FK_NAME]

    def check_integrity_tests():
        problems = []
        for result in run_tests():
            if _get(result, "constraint") == FK_NAME:
                continue
            status = _get(result, "status")
            if status != "pass":
                problems.append("%s: %s %s" % (_get(result, "name"), status,
                                               _get(result, "message")))
        return problems

    def check_cleanup():
        if args.keep:
            print("kept schema %s" % schema)
            return []
        for node in list(nodes.values())[::-1]:
            for statement in dialect.drop_table(node):
                conn.execute(statement)
        for node in deployer.audit_nodes(schema, repo_root=repo_root):
            for statement in dialect.drop_table(node):
                conn.execute(statement)
        try:
            conn.execute("DROP SCHEMA %s" % schema)
        except Exception:
            pass
        return []

    functions = {
        "deploy": check_deploy,
        "introspect": check_introspect,
        "idempotent": check_idempotent,
        "valid_rows": check_valid_rows,
        "orphan": check_orphan,
        "integrity_tests": check_integrity_tests,
        "cleanup": check_cleanup,
    }

    passed = 0
    failed = False
    for name in CHECKS:
        if failed and name != "cleanup":
            print("SKIP %s" % name)
            continue
        try:
            problems = functions[name]()
        except Exception as exc:
            problems = [str(exc)]
        if problems:
            failed = True
            print("FAIL %s: %s" % (name, "; ".join(problems)))
        else:
            passed += 1
            print("PASS %s" % name)

    conn.close()
    print("Conformance: %d/%d checks passed on %s (%s)"
          % (passed, len(CHECKS), adapter_type, target_name))
    return 0 if passed == len(CHECKS) else 1
