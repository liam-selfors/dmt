"""dmt conformance: proves dmt works against a real target in a scratch schema."""

import argparse
import importlib.util
import os
import sys
import uuid

PACKAGE = "dmt_conformance"
FK_NAME = "fk_cf_order_cf_customer"
CHECKS = ["deploy", "introspect", "idempotent", "valid_rows", "orphan",
          "integrity_tests", "cleanup"]


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path, search = pkg_init, [os.path.dirname(pkg_init)]
    else:
        path, search = os.path.join(base, name + ".py"), None
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# Reference model
# ---------------------------------------------------------------------------

def _uid(name):
    return "entity.%s.%s" % (PACKAGE, name)


def _reference_manifest(schema, project_name, target_name, adapter_type, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)

    def node(name, **kw):
        return mt.Node(unique_id=_uid(name), resource_type="entity",
                       package=PACKAGE, name=name, schema=schema, **kw)

    customer = node(
        "cf_customer",
        description="Conformance customers",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False, identity=True),
            mt.Column(name="email", type="string(320)", nullable=False),
            mt.Column(name="status", type="string(10)", default="'new'"),
            mt.Column(name="created_at", type="timestamp_tz"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_customer", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_cf_customer_email", columns=["email"])],
    )
    order = node(
        "cf_order",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(12,2)"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_order", columns=["id"]),
        foreign_keys=[mt.ForeignKey(name=FK_NAME, columns=["customer_id"],
                                    ref_unique_id=_uid("cf_customer"),
                                    referenced_columns=["id"])],
        checks=[
            mt.Check(name="ck_cf_order_1", expression="amount >= 0"),
            mt.Check(name="ck_cf_order_2",
                     expression="amount is null or amount <= 1000000000"),
        ],
        indexes=[mt.Index(name="ix_cf_order_customer_id", columns=["customer_id"])],
    )
    note = node(
        "cf_note",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="body", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_cf_note", columns=["id"]),
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name=target_name,
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={_get(n, "unique_id"): n for n in (customer, order, note)},
    )


def reference_manifest(schema: str, project_name: str, target_name: str, adapter_type: str):
    return _reference_manifest(schema, project_name, target_name, adapter_type, None)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _HelpExit(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        raise _HelpExit(status)


def _is_connection_failed(exc):
    return any(c.__name__ == "ConnectionFailed" for c in type(exc).__mro__)


def main(argv: list, *, repo_root: str = None) -> int:
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _Parser(prog="dmt conformance", allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    parser.add_argument("--keep", action="store_true",
                        help="Keep the scratch schema after the run")

    if not argv or argv[0] != "conformance":
        parser.print_usage(sys.stderr)
        return 3
    try:
        args = parser.parse_args(list(argv[1:]))
    except _UsageError:
        return 3
    except _HelpExit:
        return 0

    try:
        ctx = compile_task.build_context(args, repo_root=repo_root)
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        return 3

    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    adapter = _get(target, "type")
    target_name = _get(target, "target_name")

    connectors = _load("connectors", "connectors", repo_root)
    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except Exception as exc:
        if _is_connection_failed(exc):
            sys.stderr.write("%s\n" % exc)
            return 4
        raise

    planner = _load("migration-planner", "migration_planner", repo_root)
    executor = _load("deploy-executor", "deploy_executor", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    itests = _load("integrity-tests", "integrity_tests", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)

    schema = "dmt_conformance_" + uuid.uuid4().hex[:8]
    manifest = _reference_manifest(schema, PACKAGE, target_name, adapter, repo_root)
    nodes = _get(manifest, "nodes")
    customer = nodes[_uid("cf_customer")]
    order = nodes[_uid("cf_order")]
    note = nodes[_uid("cf_note")]
    q = dialect.quote_identifier
    st = {}

    def run_tests():
        modes = _get(st["plan"], "enforcement")
        tests = itests.build_tests(manifest, modes, dialect, repo_root=repo_root)
        return itests.run_tests(tests, conn, dialect)

    def insert_order(order_id, customer_id, amount):
        conn.execute(
            "INSERT INTO %s (%s, %s, %s) VALUES (?, ?, ?)"
            % (dialect.relation(order), q("id"), q("customer_id"), q("amount")),
            [order_id, customer_id, amount])

    def check_deploy():
        for sql in dialect.create_schema(schema):
            conn.execute(sql)
        empty = mt.Manifest(
            metadata=mt.new_metadata(), project_name=None,
            target_name=target_name, adapter_type=adapter,
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={})
        st["plan"] = planner.plan(manifest, empty, dialect, previous=None,
                                  repo_root=repo_root)
        result = executor.apply(st["plan"], conn, dialect, manifest=manifest,
                                audit_schema=schema, repo_root=repo_root)
        status = _get(result, "status")
        if status == "success":
            return []
        for step in _get(result, "steps"):
            if _get(step, "status") == "error":
                return [_get(step, "message")]
        return ["apply status %s" % status]

    def check_introspect():
        catalog = introspector.introspect(conn, dialect, [schema], repo_root=repo_root)
        st["catalog"] = catalog
        by_name = {}
        for cnode in _get(catalog, "nodes").values():
            by_name[_get(cnode, "name").lower()] = cnode
        reasons = []
        for node in nodes.values():
            name = _get(node, "name")
            found = by_name.get(name.lower())
            if found is None:
                reasons.append("%s missing from the catalog" % name)
                continue
            have = {_get(c, "name").lower() for c in _get(found, "columns")}
            missing = [_get(c, "name") for c in _get(node, "columns")
                       if _get(c, "name").lower() not in have]
            if missing:
                reasons.append("%s missing columns %s" % (name, ", ".join(missing)))
        return reasons

    def check_idempotent():
        second = planner.plan(manifest, st["catalog"], dialect, previous=manifest,
                              repo_root=repo_root)
        steps = _get(second, "steps")
        if steps:
            return ["second plan has %d steps: %s" % (
                len(steps), "; ".join(_get(s, "description") for s in steps))]
        return []

    def check_valid_rows():
        rel = dialect.relation(customer)
        conn.execute("INSERT INTO %s (%s) VALUES (?)" % (rel, q("email")),
                     ["conformance@example.com"])
        rows = conn.query("SELECT %s FROM %s WHERE %s = ?" % (q("id"), rel, q("email")),
                          ["conformance@example.com"])
        insert_order(1, _get(rows[0], "id"), 10)
        return []

    def check_orphan():
        mode = _get(st["plan"], "enforcement")[_uid("cf_order")][FK_NAME]
        if mode == "native":
            try:
                insert_order(2, 999999, 5)
            except Exception:
                return []
            return ["orphan row accepted although %s is native" % FK_NAME]
        insert_order(2, 999999, 5)
        for r in _get(run_tests(), "results"):
            if _get(r, "constraint") == FK_NAME and _get(r, "status") == "fail":
                return []
        return ["the integrity test of %s did not report the orphan" % FK_NAME]

    def check_integrity_tests():
        return ["%s: %s %s" % (_get(r, "name"), _get(r, "status"), _get(r, "message"))
                for r in _get(run_tests(), "results")
                if _get(r, "constraint") != FK_NAME and _get(r, "status") != "pass"]

    def check_cleanup():
        if args.keep:
            print("kept schema %s" % schema)
            return []
        for node in [order, customer, note] + list(
                executor.audit_nodes(schema, repo_root=repo_root)):
            for sql in dialect.drop_table(node):
                conn.execute(sql)
        try:
            conn.execute("DROP SCHEMA %s" % q(schema))
        except Exception:
            pass
        return []

    def run_check(name, fn):
        try:
            reasons = fn()
        except Exception as exc:
            reasons = [str(exc)]
        if reasons:
            print("FAIL %s: %s" % (name, "; ".join(reasons)))
            return False
        print("PASS %s" % name)
        return True

    checks = [("deploy", check_deploy), ("introspect", check_introspect),
              ("idempotent", check_idempotent), ("valid_rows", check_valid_rows),
              ("orphan", check_orphan), ("integrity_tests", check_integrity_tests)]
    passed = 0
    failed = False
    try:
        for name, fn in checks:
            if failed:
                print("SKIP %s" % name)
                continue
            if run_check(name, fn):
                passed += 1
            else:
                failed = True
        if run_check("cleanup", check_cleanup):
            passed += 1
    finally:
        conn.close()

    total = len(CHECKS)
    print("Conformance: %d/%d checks passed on %s (%s)"
          % (passed, total, adapter, target_name))
    return 0 if passed == total else 1
