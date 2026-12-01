"""dmt conformance: prove dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import secrets
import sys

PACKAGE = "dmt_conformance"
CHECKS = ["deploy", "introspect", "idempotent", "valid_rows", "orphan",
          "integrity_tests", "cleanup"]
FK_NAME = "fk_cf_order_cf_customer"


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _gen_dir(slug, repo_root):
    if repo_root is not None:
        d = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(d):
            return d
    return os.path.join(_tool_root(), "gen", slug)


def _load(slug, name, repo_root):
    d = _gen_dir(slug, repo_root)
    path = os.path.join(d, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(d, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _is_connection_failed(exc):
    return any(cls.__name__ == "ConnectionFailed" for cls in type(exc).__mro__)


# ---------------------------------------------------------------------------
# Reference model
# ---------------------------------------------------------------------------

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
        checks=[mt.Check(name="ck_cf_order_1", expression="amount >= 0")],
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write(self.format_usage())
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _Exit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


def _build_parser(ct):
    parser = _Parser(prog="dmt conformance", allow_abbrev=False)
    ct.add_common_arguments(parser)
    parser.add_argument("--keep", action="store_true",
                        help="Keep the scratch schema after the run")
    return parser


def main(argv, *, repo_root=None):
    ct = _load("compile-task", "compile_task", repo_root)
    parser = _build_parser(ct)
    argv = list(argv)
    if not argv or argv[0] != "conformance":
        sys.stderr.write(parser.format_usage())
        return 3
    try:
        args = parser.parse_args(argv[1:])
    except _Exit as e:
        return e.status

    try:
        ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    except Exception as e:
        print("error: %s" % e, file=sys.stderr)
        return 4 if _is_connection_failed(e) else 3

    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    project_name = _get(project, "name")
    target_name = _get(target, "target_name")
    adapter = _get(target, "type")

    connectors = _load("connectors", "connectors", repo_root)
    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except Exception as e:
        if _is_connection_failed(e):
            print("error: %s" % e, file=sys.stderr)
            return 4
        raise

    try:
        return _run(conn, dialect, project_name, target_name, adapter,
                    _get(target, "database"), args.keep, repo_root)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def _run(conn, dialect, project_name, target_name, adapter, database, keep, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    mp = _load("migration-planner", "migration_planner", repo_root)
    de = _load("deploy-executor", "deploy_executor", repo_root)
    ci = _load("catalog-introspector", "catalog_introspector", repo_root)
    it = _load("integrity-tests", "integrity_tests", repo_root)

    schema = "dmt_conformance_" + secrets.token_hex(4)
    manifest = _reference_manifest(schema, project_name, target_name, adapter, repo_root)
    entities = list(manifest.nodes.values())
    customer, order, _note = entities
    q = dialect.quote_identifier
    state = {}

    for sql in dialect.create_schema(schema):
        conn.execute(sql)

    def check_deploy():
        empty = mt.Manifest(
            metadata=mt.new_metadata(), project_name=None,
            target_name=target_name, adapter_type=adapter,
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={})
        p = mp.plan(manifest, empty, dialect, previous=None, repo_root=repo_root)
        state["plan"] = p
        result = de.apply(p, conn, dialect, manifest=manifest,
                          audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return []
        for step in _get(result, "steps") or []:
            if _get(step, "status") == "error":
                return [_get(step, "message")]
        return ["apply status %s" % status]

    def check_introspect():
        catalog = ci.introspect(conn, dialect, [schema], database=database,
                                repo_root=repo_root)
        state["catalog"] = catalog
        found = {}
        for n in (_get(catalog, "nodes") or {}).values():
            key = (str(_get(n, "schema")).lower(), str(_get(n, "name")).lower())
            found[key] = n
        problems = []
        for e in entities:
            n = found.get((schema.lower(), e.name.lower()))
            if n is None:
                problems.append("%s missing from the catalog" % e.name)
                continue
            have = {str(_get(c, "name")).lower() for c in _get(n, "columns") or []}
            missing = [c.name for c in e.columns if c.name.lower() not in have]
            if missing:
                problems.append("%s missing columns %s" % (e.name, ", ".join(missing)))
        return problems

    def check_idempotent():
        p2 = mp.plan(manifest, state["catalog"], dialect, previous=manifest,
                     repo_root=repo_root)
        steps = _get(p2, "steps") or []
        if not steps:
            return []
        return ["second plan has %d steps: %s" % (
            len(steps), "; ".join(_get(s, "description") for s in steps))]

    def insert_order(order_id, customer_id):
        conn.execute(
            "INSERT INTO %s (%s, %s, %s) VALUES (?, ?, ?)" % (
                dialect.relation(order), q("id"), q("customer_id"), q("amount")),
            [order_id, customer_id, 10])

    def check_valid_rows():
        rel = dialect.relation(customer)
        email = "conformance@example.com"
        conn.execute("INSERT INTO %s (%s) VALUES (?)" % (rel, q("email")), [email])
        rows = conn.query("SELECT %s AS id FROM %s WHERE %s = ?" % (
            q("id"), rel, q("email")), [email])
        insert_order(1, _get(rows[0], "id"))
        return []

    def modes():
        return _get(state["plan"], "enforcement") or {}

    def run_tests():
        tests = it.build_tests(manifest, modes(), dialect, repo_root=repo_root)
        return it.run_tests(tests, conn, dialect)

    def is_orphan_test(r):
        return (_get(r, "unique_id") == order.unique_id
                and _get(r, "constraint") == FK_NAME)

    def check_orphan():
        mode = _get(_get(modes(), order.unique_id) or {}, FK_NAME)
        if mode == "native":
            try:
                insert_order(2, 999999)
            except Exception:
                return []
            return ["orphan row accepted although %s is native" % FK_NAME]
        insert_order(2, 999999)
        run = run_tests()
        for r in _get(run, "results") or []:
            if is_orphan_test(r) and _get(r, "status") == "fail":
                return []
        return ["the integrity test of %s did not report the orphan" % FK_NAME]

    def check_integrity_tests():
        run = run_tests()
        return ["%s: %s %s" % (_get(r, "name"), _get(r, "status"), _get(r, "message"))
                for r in _get(run, "results") or []
                if not is_orphan_test(r) and _get(r, "status") != "pass"]

    def check_cleanup():
        if keep:
            print("kept schema %s" % schema)
            return []
        drops = list(reversed(entities)) + list(de.audit_nodes(schema, repo_root=repo_root))
        for n in drops:
            for sql in dialect.drop_table(n):
                conn.execute(sql)
        try:
            conn.execute("DROP SCHEMA %s" % q(schema))
        except Exception:
            pass
        return []

    funcs = {
        "deploy": check_deploy, "introspect": check_introspect,
        "idempotent": check_idempotent, "valid_rows": check_valid_rows,
        "orphan": check_orphan, "integrity_tests": check_integrity_tests,
        "cleanup": check_cleanup,
    }

    passed = 0
    failed = False
    for name in CHECKS:
        if failed and name != "cleanup":
            print("SKIP %s" % name)
            continue
        try:
            problems = funcs[name]()
        except Exception as e:
            problems = [str(e)]
        if problems:
            failed = True
            print("FAIL %s: %s" % (name, "; ".join(problems)))
        else:
            passed += 1
            print("PASS %s" % name)

    print("Conformance: %d/%d checks passed on %s (%s)" % (
        passed, len(CHECKS), adapter, target_name))
    return 0 if passed == len(CHECKS) else 1
