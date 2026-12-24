"""dmt conformance: prove dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import secrets
import sys

PACKAGE = "dmt_conformance"
FK_NAME = "fk_cf_order_cf_customer"
USAGE = "usage: dmt conformance [common] [--keep]"


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Reference model


def _reference_manifest(schema, project_name, target_name, adapter_type, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    Column, KeyConstraint = mt.Column, mt.KeyConstraint

    def uid(name):
        return "entity.%s.%s" % (PACKAGE, name)

    def node(name, **kwargs):
        return mt.Node(
            unique_id=uid(name),
            resource_type="entity",
            package=PACKAGE,
            name=name,
            schema=schema,
            **kwargs
        )

    customer = node(
        "cf_customer",
        description="Conformance customers",
        columns=[
            Column(name="id", type="bigint", nullable=False, identity=True),
            Column(name="email", type="string(320)", nullable=False),
            Column(name="status", type="string(10)", default="'new'"),
            Column(name="created_at", type="timestamp_tz"),
        ],
        primary_key=KeyConstraint(name="pk_cf_customer", columns=["id"]),
        unique_keys=[KeyConstraint(name="uq_cf_customer_email", columns=["email"])],
    )
    order = node(
        "cf_order",
        columns=[
            Column(name="id", type="bigint", nullable=False),
            Column(name="customer_id", type="bigint", nullable=False),
            Column(name="amount", type="decimal(12,2)"),
        ],
        primary_key=KeyConstraint(name="pk_cf_order", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name=FK_NAME,
                columns=["customer_id"],
                ref_unique_id=uid("cf_customer"),
                referenced_columns=["id"],
            )
        ],
        checks=[
            mt.Check(name="ck_cf_order_1", expression="amount >= 0"),
            mt.Check(name="ck_cf_order_2", expression="amount is null or amount <= 1000000000"),
        ],
        indexes=[mt.Index(name="ix_cf_order_customer_id", columns=["customer_id"])],
    )
    note = node(
        "cf_note",
        columns=[
            Column(name="id", type="integer", nullable=False),
            Column(name="body", type="string"),
        ],
        primary_key=KeyConstraint(name="pk_cf_note", columns=["id"]),
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name=target_name,
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in (customer, order, note)},
    )


def reference_manifest(schema, project_name, target_name, adapter_type):
    return _reference_manifest(schema, project_name, target_name, adapter_type, None)


# ---------------------------------------------------------------------------
# CLI


class _UsageError(Exception):
    pass


class _HelpExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        raise _HelpExit(status)


def main(argv, *, repo_root=None):
    if not argv or argv[0] != "conformance":
        print(USAGE, file=sys.stderr)
        return 3

    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _Parser(prog="dmt conformance", allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    parser.add_argument("--keep", action="store_true",
                        help="Keep the scratch schema after the run")
    try:
        args = parser.parse_args(argv[1:])
    except _HelpExit:
        return 0
    except _UsageError:
        return 3

    try:
        ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 3

    connectors = _load("connectors", "connectors", repo_root)
    planner = _load("migration-planner", "migration_planner", repo_root)
    deploy = _load("deploy-executor", "deploy_executor", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    integrity = _load("integrity-tests", "integrity_tests", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)

    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    adapter = _get(target, "type")
    target_name = _get(target, "target_name")

    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4

    schema = "dmt_conformance_" + secrets.token_hex(4)
    manifest = _reference_manifest(schema, _get(project, "name"), target_name, adapter, repo_root)
    nodes = manifest.nodes
    customer = nodes["entity.%s.cf_customer" % PACKAGE]
    order = nodes["entity.%s.cf_order" % PACKAGE]
    q = dialect.quote_identifier
    state = {}

    def check_deploy():
        empty = mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                            target_name=target_name, adapter_type=adapter, nodes={})
        p = planner.plan(manifest, empty, dialect, previous=None, repo_root=repo_root)
        state["plan"] = p
        result = deploy.apply(p, conn, dialect, manifest=manifest,
                              audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return None
        for step in _get(result, "steps"):
            if _get(step, "status") == "error":
                return _get(step, "message")
        return "apply status %s" % status

    def check_introspect():
        catalog = introspector.introspect(conn, dialect, [schema], repo_root=repo_root)
        state["catalog"] = catalog
        found = {}
        for t in _get(catalog, "nodes").values():
            found[(str(_get(t, "schema")).lower(), str(_get(t, "name")).lower())] = t
        problems = []
        for n in nodes.values():
            t = found.get((n.schema.lower(), n.name.lower()))
            if t is None:
                problems.append("%s missing from the catalog" % n.name)
                continue
            have = {str(_get(c, "name")).lower() for c in _get(t, "columns")}
            missing = [c.name for c in n.columns if c.name.lower() not in have]
            if missing:
                problems.append("%s missing columns %s" % (n.name, ", ".join(missing)))
        return "; ".join(problems) or None

    def check_idempotent():
        p2 = planner.plan(manifest, state["catalog"], dialect, previous=manifest,
                          repo_root=repo_root)
        steps = _get(p2, "steps")
        if not steps:
            return None
        return "second plan has %d steps: %s" % (
            len(steps), "; ".join(_get(s, "description") for s in steps))

    def insert_order(order_id, customer_id, amount):
        conn.execute(
            "INSERT INTO %s (%s, %s, %s) VALUES (?, ?, ?)"
            % (dialect.relation(order), q("id"), q("customer_id"), q("amount")),
            [order_id, customer_id, amount])

    def check_valid_rows():
        email = "conformance@example.com"
        conn.execute("INSERT INTO %s (%s) VALUES (?)"
                     % (dialect.relation(customer), q("email")), [email])
        rows = conn.query("SELECT %s AS id FROM %s WHERE %s = ?"
                          % (q("id"), dialect.relation(customer), q("email")), [email])
        insert_order(1, _get(rows[0], "id"), 10)
        return None

    def fk_tests():
        tests = integrity.build_tests(manifest, _get(state["plan"], "enforcement"),
                                      dialect, repo_root=repo_root)
        fk = [t for t in tests
              if _get(t, "kind") == "foreign_key" and _get(t, "constraint") == FK_NAME]
        rest = [t for t in tests if not (
            _get(t, "kind") == "foreign_key" and _get(t, "constraint") == FK_NAME)]
        return fk, rest

    def check_orphan():
        modes = _get(_get(state["plan"], "enforcement"), order.unique_id)
        if _get(modes, FK_NAME) == "native":
            try:
                insert_order(2, 999999, 5)
            except connectors.QueryError:
                return None
            return "orphan row accepted although %s is native" % FK_NAME
        insert_order(2, 999999, 5)
        fk, _rest = fk_tests()
        run = integrity.run_tests(fk, conn, dialect)
        if any(_get(r, "status") == "fail" for r in _get(run, "results")):
            return None
        return "the integrity test of %s did not report the orphan" % FK_NAME

    def check_integrity_tests():
        _fk, rest = fk_tests()
        run = integrity.run_tests(rest, conn, dialect)
        problems = ["%s: %s %s" % (_get(r, "name"), _get(r, "status"), _get(r, "message"))
                    for r in _get(run, "results") if _get(r, "status") != "pass"]
        return "; ".join(problems) or None

    def check_cleanup():
        if args.keep:
            print("kept schema %s" % schema)
            return None
        for n in reversed(list(nodes.values())):
            for sql in dialect.drop_table(n):
                conn.execute(sql)
        for n in deploy.audit_nodes(schema, repo_root=repo_root):
            for sql in dialect.drop_table(n):
                conn.execute(sql)
        try:
            conn.execute("DROP SCHEMA %s" % q(schema))
        except Exception:
            pass
        return None

    def run(name, fn):
        try:
            reason = fn()
        except Exception as exc:
            reason = str(exc)
        if reason is None:
            print("PASS %s" % name)
            return True
        print("FAIL %s: %s" % (name, reason))
        return False

    checks = [
        ("deploy", check_deploy),
        ("introspect", check_introspect),
        ("idempotent", check_idempotent),
        ("valid_rows", check_valid_rows),
        ("orphan", check_orphan),
        ("integrity_tests", check_integrity_tests),
    ]
    passed = 0
    try:
        for sql in dialect.create_schema(schema):
            conn.execute(sql)
        failed = False
        for name, fn in checks:
            if failed:
                print("SKIP %s" % name)
                continue
            if run(name, fn):
                passed += 1
            else:
                failed = True
        if run("cleanup", check_cleanup):
            passed += 1
    finally:
        conn.close()

    total = len(checks) + 1
    print("Conformance: %d/%d checks passed on %s (%s)" % (passed, total, adapter, target_name))
    return 0 if passed == total else 1
