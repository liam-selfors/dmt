"""dmt conformance: proves dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import sys
import uuid

PACKAGE = "dmt_conformance"
CHECKS = ["deploy", "introspect", "idempotent", "valid_rows", "orphan",
          "integrity_tests", "cleanup"]
FK_NAME = "fk_cf_order_cf_customer"
USAGE = "usage: dmt conformance [common] [--keep]"


# ---------------------------------------------------------------- loading

def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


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
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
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

    def uid(name):
        return "entity.%s.%s" % (PACKAGE, name)

    customer = mt.Node(
        unique_id=uid("cf_customer"), resource_type="entity", package=PACKAGE,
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
        unique_id=uid("cf_order"), resource_type="entity", package=PACKAGE,
        name="cf_order", schema=schema,
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(12,2)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_order", columns=["id"]),
        foreign_keys=[mt.ForeignKey(
            name=FK_NAME, columns=["customer_id"],
            ref_unique_id=uid("cf_customer"), referenced_columns=["id"])],
        checks=[
            mt.Check(name="ck_cf_order_1", expression="amount >= 0"),
            mt.Check(name="ck_cf_order_2",
                     expression="amount is null or amount <= 1000000000"),
        ],
        indexes=[mt.Index(name="ix_cf_order_customer_id", columns=["customer_id"])],
    )
    note = mt.Node(
        unique_id=uid("cf_note"), resource_type="entity", package=PACKAGE,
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
        nodes={n.unique_id: n for n in (customer, order, note)},
    )


def reference_manifest(schema, project_name, target_name, adapter_type):
    return _reference_manifest(schema, project_name, target_name, adapter_type, None)


# ---------------------------------------------------------------- CLI

class _Usage(Exception):
    pass


class _Help(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _Usage(message)

    def exit(self, status=0, message=None):
        raise _Help()


def _usage():
    print(USAGE, file=sys.stderr)


def main(argv, *, repo_root=None):
    if not argv or argv[0] != "conformance":
        _usage()
        return 3
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _Parser(prog="dmt conformance", allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    parser.add_argument("--keep", action="store_true",
                        help="Keep the scratch schema after the run")
    try:
        args = parser.parse_args(list(argv[1:]))
    except _Help:
        return 0
    except _Usage as exc:
        parser.print_usage(sys.stderr)
        print("dmt conformance: error: %s" % exc, file=sys.stderr)
        return 3

    try:
        ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 3
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    adapter = _get(target, "type")
    target_name = _get(target, "target_name")

    connectors = _load("connectors", "connectors", repo_root)
    planner = _load("migration-planner", "migration_planner", repo_root)
    executor = _load("deploy-executor", "deploy_executor", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    itests = _load("integrity-tests", "integrity_tests", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)

    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        print(str(exc), file=sys.stderr)
        return 4

    schema = "dmt_conformance_" + uuid.uuid4().hex[:8]
    manifest = _reference_manifest(schema, _get(project, "name"), target_name,
                                   adapter, repo_root)
    nodes = _get(manifest, "nodes")
    customer = nodes["entity.%s.cf_customer" % PACKAGE]
    order = nodes["entity.%s.cf_order" % PACKAGE]
    note = nodes["entity.%s.cf_note" % PACKAGE]
    q = dialect.quote_identifier
    state = {}

    def check_deploy():
        empty = mt.Manifest(
            metadata=mt.new_metadata(), project_name=None, target_name=target_name,
            adapter_type=adapter,
            defaults={"enforcement": "auto", "strict_constraints": False}, nodes={})
        p = planner.plan(manifest, empty, dialect, previous=None, repo_root=repo_root)
        state["plan"] = p
        result = executor.apply(p, conn, dialect, manifest=manifest,
                                audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return []
        for step in _get(result, "steps") or []:
            if _get(step, "status") == "error":
                return [_get(step, "message")]
        return ["apply status %s" % status]

    def check_introspect():
        catalog = introspector.introspect(conn, dialect, [schema],
                                          database=_get(target, "database"),
                                          repo_root=repo_root)
        state["catalog"] = catalog
        tables = {}
        for cnode in (_get(catalog, "nodes") or {}).values():
            if str(_get(cnode, "schema")).lower() == schema.lower():
                tables[str(_get(cnode, "name")).lower()] = cnode
        problems = []
        for node in nodes.values():
            found = tables.get(node.name.lower())
            if found is None:
                problems.append("%s missing from the catalog" % node.name)
                continue
            have = {str(_get(c, "name")).lower() for c in _get(found, "columns") or []}
            missing = [c.name for c in node.columns if c.name.lower() not in have]
            if missing:
                problems.append("%s missing columns %s" % (node.name, ", ".join(missing)))
        return problems

    def check_idempotent():
        second = planner.plan(manifest, state["catalog"], dialect, previous=manifest,
                              repo_root=repo_root)
        steps = _get(second, "steps") or []
        if steps:
            return ["second plan has %d steps: %s" % (
                len(steps), "; ".join(_get(s, "description") for s in steps))]
        return []

    def check_valid_rows():
        crel = dialect.relation(customer)
        conn.execute("INSERT INTO %s (%s) VALUES (?)" % (crel, q("email")),
                     ["conformance@example.com"])
        rows = conn.query("SELECT %s FROM %s WHERE %s = ?" % (q("id"), crel, q("email")),
                          ["conformance@example.com"])
        customer_id = _get(rows[0], "id")
        conn.execute("INSERT INTO %s (%s, %s, %s) VALUES (?, ?, ?)" % (
            dialect.relation(order), q("id"), q("customer_id"), q("amount")),
            [1, customer_id, 10])
        return []

    def fk_mode():
        enforcement = _get(state["plan"], "enforcement")
        return _get(_get(enforcement, order.unique_id), FK_NAME)

    def is_fk_test(test):
        return _get(test, "kind") == "foreign_key" and _get(test, "constraint") == FK_NAME

    def check_orphan():
        sql = "INSERT INTO %s (%s, %s, %s) VALUES (?, ?, ?)" % (
            dialect.relation(order), q("id"), q("customer_id"), q("amount"))
        if fk_mode() == "native":
            try:
                conn.execute(sql, [2, 999999, 5])
            except Exception:
                return []
            return ["orphan row accepted although %s is native" % FK_NAME]
        conn.execute(sql, [2, 999999, 5])
        tests = itests.build_tests(manifest, _get(state["plan"], "enforcement"),
                                   dialect, repo_root=repo_root)
        run = itests.run_tests([t for t in tests if is_fk_test(t)], conn, dialect)
        if any(_get(r, "status") == "fail" for r in _get(run, "results") or []):
            return []
        return ["the integrity test of %s did not report the orphan" % FK_NAME]

    def check_integrity_tests():
        tests = itests.build_tests(manifest, _get(state["plan"], "enforcement"),
                                   dialect, repo_root=repo_root)
        run = itests.run_tests([t for t in tests if not is_fk_test(t)], conn, dialect)
        return ["%s: %s %s" % (_get(r, "name"), _get(r, "status"), _get(r, "message"))
                for r in _get(run, "results") or []
                if _get(r, "status") != "pass"]

    def check_cleanup():
        if args.keep:
            print("kept schema %s" % schema)
            return []
        statements = []
        for node in (note, order, customer):
            statements.extend(dialect.drop_table(node))
        for node in executor.audit_nodes(schema, repo_root=repo_root):
            statements.extend(dialect.drop_table(node))
        try:
            for sql in statements:
                conn.execute(sql)
        finally:
            try:
                conn.execute("DROP SCHEMA %s" % q(schema))
            except Exception:
                pass
        return []

    functions = {
        "deploy": check_deploy, "introspect": check_introspect,
        "idempotent": check_idempotent, "valid_rows": check_valid_rows,
        "orphan": check_orphan, "integrity_tests": check_integrity_tests,
        "cleanup": check_cleanup,
    }

    passed = 0
    failed = False
    try:
        for stmt in dialect.create_schema(schema):
            conn.execute(stmt)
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
    finally:
        conn.close()

    print("Conformance: %d/%d checks passed on %s (%s)" % (
        passed, len(CHECKS), adapter, target_name))
    return 0 if passed == len(CHECKS) else 1
