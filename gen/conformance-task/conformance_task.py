"""dmt conformance: prove dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import sys
import uuid

USAGE = "usage: dmt conformance [common] [--keep]"

CHECKS = ["deploy", "introspect", "idempotent", "valid_rows", "orphan",
          "integrity_tests", "cleanup"]

PACKAGE = "dmt_conformance"
CUSTOMER_ID = "entity.dmt_conformance.cf_customer"
ORDER_ID = "entity.dmt_conformance.cf_order"
NOTE_ID = "entity.dmt_conformance.cf_note"
FK_NAME = "fk_cf_order_cf_customer"


# ---------------------------------------------------------------- loading

def _tool_root():
    here = os.path.dirname(os.path.realpath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _dep_dir(slug, repo_root):
    if repo_root is not None:
        d = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(d):
            return d
    return os.path.join(_tool_root(), "gen", slug)


def _load(slug, name, repo_root):
    d = _dep_dir(slug, repo_root)
    path = os.path.join(d, name + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(d, name)
        path = os.path.join(package_dir, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if package_dir else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------- reference model

def _reference_manifest(schema, project_name, target_name, adapter_type, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)

    def node(name, columns, **kw):
        return mt.Node(unique_id="entity.%s.%s" % (PACKAGE, name),
                       resource_type="entity", package=PACKAGE, name=name,
                       database=None, schema=schema, columns=columns,
                       original_file_path=None, **kw)

    customer = node(
        "cf_customer",
        [mt.Column(name="id", type="bigint", nullable=False, identity=True),
         mt.Column(name="email", type="string(320)", nullable=False),
         mt.Column(name="status", type="string(10)", default="'new'"),
         mt.Column(name="created_at", type="timestamp_tz")],
        description="Conformance customers",
        primary_key=mt.KeyConstraint(name="pk_cf_customer", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_cf_customer_email", columns=["email"])])
    order = node(
        "cf_order",
        [mt.Column(name="id", type="bigint", nullable=False),
         mt.Column(name="customer_id", type="bigint", nullable=False),
         mt.Column(name="amount", type="decimal(12,2)")],
        primary_key=mt.KeyConstraint(name="pk_cf_order", columns=["id"]),
        foreign_keys=[mt.ForeignKey(name=FK_NAME, columns=["customer_id"],
                                    ref_unique_id=CUSTOMER_ID,
                                    referenced_columns=["id"])],
        checks=[mt.Check(name="ck_cf_order_1", expression="amount >= 0")],
        indexes=[mt.Index(name="ix_cf_order_customer_id", columns=["customer_id"])])
    note = node(
        "cf_note",
        [mt.Column(name="id", type="integer", nullable=False),
         mt.Column(name="body", type="string")],
        primary_key=mt.KeyConstraint(name="pk_cf_note", columns=["id"]))

    return mt.Manifest(
        metadata=mt.new_metadata(), project_name=project_name,
        target_name=target_name, adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, order.unique_id: order,
               note.unique_id: note})


def reference_manifest(schema, project_name, target_name, adapter_type):
    return _reference_manifest(schema, project_name, target_name, adapter_type, None)


# ---------------------------------------------------------------- CLI

class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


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
    except _UsageError as exc:
        print(USAGE, file=sys.stderr)
        print("error: %s" % exc, file=sys.stderr)
        return 3

    try:
        ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 3

    connectors = _load("connectors", "connectors", repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4

    try:
        return _run(conn, connectors, dialect, project, target, args.keep, repo_root)
    finally:
        conn.close()


# ---------------------------------------------------------------- checks

def _run(conn, connectors, dialect, project, target, keep, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    planner = _load("migration-planner", "migration_planner", repo_root)
    executor = _load("deploy-executor", "deploy_executor", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    itests = _load("integrity-tests", "integrity_tests", repo_root)

    adapter_type = _get(target, "type")
    target_name = _get(target, "target_name")
    schema = "dmt_conformance_" + uuid.uuid4().hex[:8]
    manifest = _reference_manifest(schema, _get(project, "name"), target_name,
                                   adapter_type, repo_root)
    nodes = manifest.nodes
    q = dialect.quote_identifier
    state = {}

    def deploy():
        for sql in dialect.create_schema(schema):
            conn.execute(sql)
        empty = mt.Manifest(project_name=None, target_name=target_name,
                            adapter_type=adapter_type)
        plan = planner.plan(manifest, empty, dialect, previous=None, repo_root=repo_root)
        state["plan"] = plan
        result = executor.apply(plan, conn, dialect, manifest=manifest,
                                audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return []
        for step in _get(result, "steps"):
            if _get(step, "status") == "error":
                return [_get(step, "message")]
        return ["apply status %s" % status]

    def introspect():
        catalog = introspector.introspect(conn, dialect, [schema],
                                          database=_get(target, "database"),
                                          repo_root=repo_root)
        state["catalog"] = catalog
        found = {}
        for cnode in _get(catalog, "nodes").values():
            key = (str(_get(cnode, "schema")).lower(), str(_get(cnode, "name")).lower())
            found[key] = cnode
        reasons = []
        for n in nodes.values():
            cnode = found.get((schema.lower(), n.name.lower()))
            if cnode is None:
                reasons.append("%s missing from the catalog" % n.name)
                continue
            have = {str(_get(c, "name")).lower() for c in _get(cnode, "columns")}
            missing = [c.name for c in n.columns if c.name.lower() not in have]
            if missing:
                reasons.append("%s missing columns %s" % (n.name, ", ".join(missing)))
        return reasons

    def idempotent():
        second = planner.plan(manifest, state["catalog"], dialect, previous=manifest,
                              repo_root=repo_root)
        steps = _get(second, "steps")
        if not steps:
            return []
        return ["second plan has %d steps: %s" % (
            len(steps), "; ".join(_get(s, "description") for s in steps))]

    def valid_rows():
        crel = dialect.relation(nodes[CUSTOMER_ID])
        orel = dialect.relation(nodes[ORDER_ID])
        email = dialect.string_literal("conformance@example.com")
        conn.execute("INSERT INTO %s (%s) VALUES (%s)" % (crel, q("email"), email))
        rows = conn.query("SELECT %s FROM %s WHERE %s = %s"
                          % (q("id"), crel, q("email"), email))
        customer_id = _get(rows[0], "id")
        conn.execute("INSERT INTO %s (%s, %s, %s) VALUES (1, %s, 10.00)"
                     % (orel, q("id"), q("customer_id"), q("amount"), customer_id))
        return []

    def modes():
        return _get(state["plan"], "enforcement")

    def orphan():
        orel = dialect.relation(nodes[ORDER_ID])
        sql = ("INSERT INTO %s (%s, %s, %s) VALUES (2, 999999, 1.00)"
               % (orel, q("id"), q("customer_id"), q("amount")))
        fk_mode = _get(_get(modes(), ORDER_ID), FK_NAME)
        if fk_mode == "native":
            try:
                conn.execute(sql)
            except connectors.QueryError:
                return []
            return ["orphan row accepted although %s is native" % FK_NAME]
        conn.execute(sql)
        tests = itests.build_tests(manifest, modes(), dialect, repo_root=repo_root)
        run = itests.run_tests(tests, conn, dialect)
        for res in _get(run, "results"):
            if _get(res, "constraint") == FK_NAME and _get(res, "status") == "fail":
                return []
        return ["the integrity test of %s did not report the orphan" % FK_NAME]

    def integrity():
        tests = itests.build_tests(manifest, modes(), dialect, repo_root=repo_root)
        run = itests.run_tests(tests, conn, dialect)
        reasons = []
        for res in _get(run, "results"):
            if _get(res, "constraint") == FK_NAME:
                continue
            if _get(res, "status") != "pass":
                reasons.append("%s: %s %s" % (_get(res, "name"), _get(res, "status"),
                                              _get(res, "message")))
        return reasons

    def cleanup():
        if keep:
            print("kept schema %s" % schema)
            return []
        reasons = []
        to_drop = [nodes[NOTE_ID], nodes[ORDER_ID], nodes[CUSTOMER_ID]]
        to_drop += list(executor.audit_nodes(schema, repo_root=repo_root))
        for n in to_drop:
            for sql in dialect.drop_table(n):
                try:
                    conn.execute(sql)
                except Exception as exc:
                    reasons.append(str(exc))
        try:
            conn.execute("DROP SCHEMA %s" % q(schema))
        except Exception:
            pass
        return reasons

    funcs = [deploy, introspect, idempotent, valid_rows, orphan, integrity]
    passed = 0
    failed = False

    def report(name, fn):
        try:
            reasons = fn()
        except Exception as exc:
            reasons = [str(exc)]
        if reasons:
            print("FAIL %s: %s" % (name, "; ".join(reasons)))
            return False
        print("PASS %s" % name)
        return True

    for name, fn in zip(CHECKS[:-1], funcs):
        if failed:
            print("SKIP %s" % name)
            continue
        if report(name, fn):
            passed += 1
        else:
            failed = True
    if report("cleanup", cleanup):
        passed += 1

    total = len(CHECKS)
    print("Conformance: %d/%d checks passed on %s (%s)"
          % (passed, total, adapter_type, target_name))
    return 0 if passed == total else 1
