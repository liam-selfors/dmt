"""deploy-task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time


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
    package = False
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        package = True
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        efile = getattr(existing, "__file__", None)
        if efile and os.path.realpath(efile) == path:
            return existing
    if package:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    def __init__(self, repo_root):
        self.repo_root = repo_root
        self.ct = _load("compile-task", "compile_task", repo_root)
        self.mt = _load("manifest-types", "manifest_types", repo_root)
        self.cn = _load("connectors", "connectors", repo_root)
        self.ci = _load("catalog-introspector", "catalog_introspector", repo_root)
        self.mp = _load("migration-planner", "migration_planner", repo_root)
        self.de = _load("deploy-executor", "deploy_executor", repo_root)
        self.da = _load("dialect-core", "dialect_core", repo_root)
        self.it = _load("integrity-tests", "integrity_tests", repo_root)
        self.se = _load("selector-engine", "selector_engine", repo_root)
        self.sc = _load("state-compare", "state_compare", repo_root)
        self.cf = _load("constraint-fixtures", "constraint_fixtures", repo_root)


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(self.format_usage() + "%s: error: %s\n" % (self.prog, message))

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


_VERBS = ("debug", "plan", "apply", "test", "unlock")

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer")
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _add_selection(p):
    p.add_argument("--select", "-s", nargs="+", action="extend", metavar="S",
                   help="Include the entities these selectors match (repeatable)")
    p.add_argument("--exclude", nargs="+", action="extend", metavar="S",
                   help="Leave out the entities these selectors match (repeatable)")
    p.add_argument("--state", metavar="DIR",
                   help="Read the previous manifest from DIR/manifest.json instead of the audit table")


def _add_sample_size(p):
    p.add_argument("--sample-size", type=_positive_int, metavar="N",
                   help="Violating rows to report per failing test (default: 5)")


def _add_preflight(p):
    p.add_argument("--preflight", action="store_true",
                   help="Count existing rows that violate each constraint the plan would enforce, "
                        "and stop before applying if any do")


def _build_parser(D, verb):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    D.ct.add_common_arguments(p)
    if verb == "plan":
        _add_selection(p)
        p.add_argument("--offline", action="store_true",
                       help="Plan against an empty catalog without connecting")
        p.add_argument("--detailed-exitcode", action="store_true",
                       help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)")
        _add_preflight(p)
        _add_sample_size(p)
    elif verb == "apply":
        _add_selection(p)
        p.add_argument("--allow-destructive", action="store_true",
                       help="Allow steps that drop or rebuild objects or narrow types")
        p.add_argument("--plan", metavar="FILE",
                       help="Apply this saved plan.json, refused when it is stale")
        p.add_argument("--break-lock", action="store_true",
                       help="Release a stale deploy lock before applying")
        _add_preflight(p)
        _add_sample_size(p)
        p.add_argument("--skip-convergence-check", action="store_true",
                       help="Do not re-plan after a successful apply to confirm nothing is left to change")
    elif verb == "test":
        _add_selection(p)
        p.add_argument("--all", action="store_true",
                       help="Also test constraints the target enforces natively, and NOT NULL columns")
        _add_sample_size(p)
        p.add_argument("--fixtures", action="store_true",
                       help="Run the project's constraint fixtures instead of the integrity tests")
    return p


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

_CODES = {"ConfigError": 3, "SelectorError": 3, "ConnectionFailed": 4,
          "PolicyRefused": 2, "LockHeld": 2}

_REFUSED = ("PolicyRefused", "LockHeld")


def _class_names(exc):
    return [cls.__name__ for cls in type(exc).__mro__]


def _exit_code(exc):
    for name in _class_names(exc):
        if name in _CODES:
            return _CODES[name]
    return 1


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except _UsageError as e:
        sys.stderr.write(str(e))
        return 3
    except _Exit as e:
        return e.status
    except Exception as e:  # noqa: BLE001 - no exception escapes main
        print("error: %s" % (e,), file=sys.stderr)
        return _exit_code(e)


def _main(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        print(_USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    D = _Deps(repo_root)
    args = _build_parser(D, verb).parse_args(argv[1:])
    if verb == "plan" and args.preflight and args.offline:
        print("--preflight needs a connection; it cannot be combined with --offline", file=sys.stderr)
        return 3
    if verb == "debug":
        return _debug(D, args)
    if verb == "plan":
        return _plan_verb(D, args)
    if verb == "apply":
        return _apply_verb(D, args)
    if verb == "test":
        if args.fixtures:
            return _fixtures_verb(D, args)
        return _test_verb(D, args)
    return _unlock_verb(D, args)


def run_results(command, status, results, elapsed_seconds):
    return _run_results(_load("manifest-types", "manifest_types", None),
                        command, status, results, elapsed_seconds)


def _run_results(mt, command, status, results, elapsed_seconds):
    return {"metadata": mt.new_metadata(), "command": command, "status": status,
            "elapsed_seconds": elapsed_seconds, "results": list(results)}


def _write_run_results(D, target_dir, command, status, results, started):
    data = _run_results(D.mt, command, status, results, time.monotonic() - started)
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, default=str))
        f.write("\n")


# ---------------------------------------------------------------------------
# Shared steps
# ---------------------------------------------------------------------------

def _context(D, args):
    return D.ct.build_context(args, needs_target=True, repo_root=D.repo_root)


def _compile(D, ctx):
    outcome = D.ct.compile_context(ctx, repo_root=D.repo_root)
    if not _g(outcome, "ok"):
        D.ct.print_diagnostics(_g(outcome, "diagnostics"), sys.stderr)
        return None
    return _g(outcome, "manifest")


def _state(D, args):
    if args.state:
        return D.sc.load_state(args.state, repo_root=D.repo_root)
    return None


def _selection(D, args, manifest, state):
    if args.select or args.exclude:
        return D.se.select(manifest, args.select, args.exclude, previous=state,
                           repo_root=D.repo_root)
    return None


def _audit_schema(ctx):
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    return _g(_g(project, "defaults") or {}, "audit_schema") or _g(target, "schema")


def _introspect(D, conn, dialect, manifest, target):
    return D.ci.introspect(conn, dialect, D.ci.schemas_for(manifest, extra=[]),
                           database=_g(target, "database"), repo_root=D.repo_root)


def _print_plan_error(e):
    for message in e.messages:
        print(message, file=sys.stderr)


def _reasons(step):
    return _g(step, "reasons") or []


def _rk(D, node):
    return D.mt.relation_key(node)


def _catalog_index(D, catalog):
    by_key = {}
    for cnode in (_g(catalog, "nodes") or {}).values():
        by_key.setdefault(_rk(D, cnode).lower(), cnode)
    return by_key


def _catalog_for(D, dnode, by_key):
    key = _rk(D, dnode)
    renamed = _g(dnode, "renamed_from")
    if renamed:
        parts = key.split(".")
        parts[-1] = renamed
        old = by_key.get(".".join(parts).lower())
        if old is not None:
            return old
    return by_key.get(key.lower())


def _column(node, name):
    for col in _g(node, "columns") or []:
        if (_g(col, "name") or "").lower() == (name or "").lower():
            return col
    return None


# ---------------------------------------------------------------------------
# Refusals (R-DTASK-015, R-DTASK-016)
# ---------------------------------------------------------------------------

def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column,
            "path": path, "message": message}


def _e501(D, plan, manifest, catalog, dialect, conn):
    nodes = _g(manifest, "nodes") or {}
    by_key = _catalog_index(D, catalog)
    refusals, seen, has_rows = [], set(), {}
    aligned = None
    for step in _g(plan, "steps") or []:
        for reason in _reasons(step):
            if _g(reason, "kind") != "add_column":
                continue
            if not _g(_g(reason, "detail") or {}, "requires_empty_table"):
                continue
            dnode = nodes.get(_g(step, "unique_id"))
            colname = _g(reason, "column")
            col = _column(dnode, colname)
            if col is not None and _g(col, "identity"):
                continue
            rkey = _rk(D, dnode)
            key = (rkey.lower(), colname.lower())
            if key in seen:
                continue
            cnode = _catalog_for(D, dnode, by_key)
            ckey = _rk(D, cnode).lower()
            if ckey not in has_rows:
                if aligned is None:
                    aligned = D.da.align_names(manifest, catalog, dialect)[1]
                sql = aligned.limit_query("SELECT 1 AS dmt_row FROM " + aligned.relation(cnode), 1)
                has_rows[ckey] = bool(conn.query(sql))
            if not has_rows[ckey]:
                continue
            seen.add(key)
            refusals.append(_refusal(
                "E501", rkey, colname, _g(dnode, "original_file_path"),
                "Cannot add %s.%s: the table has rows, and the column is not nullable and has "
                "no default. Give it a default, or add it as nullable, fill it, and then set "
                "nullable: false." % (rkey, colname)))
    return refusals


_BLOCKERS = ("rebuild_table", "rename_table", "rename_column", "drop_column",
             "alter_column_type", "alter_column_nullable")


def _e502(D, plan, manifest, catalog, dialect):
    if not _g(_g(dialect, "capabilities"), "index_blocks_alter"):
        return []
    nodes = _g(manifest, "nodes") or {}
    by_key = _catalog_index(D, catalog)
    cat_nodes = list((_g(catalog, "nodes") or {}).values())
    by_uid = {(_g(c, "unique_id") or "").lower(): c for c in cat_nodes}
    desired_for = {}
    for dnode in nodes.values():
        if _g(dnode, "resource_type") != "entity":
            continue
        cnode = _catalog_for(D, dnode, by_key)
        if cnode is not None:
            desired_for.setdefault(_g(cnode, "unique_id").lower(), dnode)
    steps = _g(plan, "steps") or []
    dropped = set()
    for step in steps:
        if _g(step, "kind") == "drop_table":
            cnode = by_key.get((_g(step, "relation_key") or "").lower())
            if cnode is not None:
                dropped.add(_g(cnode, "unique_id").lower())

    def fk_name(owner, fk):
        odn = desired_for.get(_g(owner, "unique_id").lower())
        if odn is not None:
            ref_cat = by_uid.get((_g(fk, "ref_unique_id") or "").lower())
            cols = [c.lower() for c in _g(fk, "columns") or []]
            for dfk in _g(odn, "foreign_keys") or []:
                ref_dn = nodes.get(_g(dfk, "ref_unique_id"))
                if ref_dn is None or ref_cat is None:
                    continue
                if _catalog_for(D, ref_dn, by_key) is not ref_cat:
                    continue
                if [c.lower() for c in _g(dfk, "columns") or []] == cols:
                    return _g(dfk, "name")
        return _g(fk, "name")

    refusals, seen = [], set()
    for step in steps:
        dnode = nodes.get(_g(step, "unique_id"))
        if dnode is not None:
            cnode = _catalog_for(D, dnode, by_key)
        else:
            cnode = by_key.get((_g(step, "relation_key") or "").lower())
        if cnode is None:
            continue
        if _g(step, "kind") == "rebuild_table":
            changes = [("rebuild_table", None)]
        else:
            changes = []
            for reason in _reasons(step):
                kind = _g(reason, "kind")
                colname = _g(reason, "column")
                if kind in _BLOCKERS:
                    changes.append((kind, colname))
                elif kind == "add_column":
                    col = _column(dnode, colname)
                    if col is not None and not _g(col, "nullable"):
                        changes.append((kind, colname))
        if not changes:
            continue
        cuid = _g(cnode, "unique_id").lower()
        rkey = _rk(D, dnode) if dnode is not None else _rk(D, cnode)
        path = _g(dnode, "original_file_path") if dnode is not None else None
        for kind, colname in changes:
            for other in cat_nodes:
                ouid = _g(other, "unique_id").lower()
                if ouid == cuid or ouid in dropped:
                    continue
                for fk in _g(other, "foreign_keys") or []:
                    if (_g(fk, "ref_unique_id") or "").lower() != cuid:
                        continue
                    key = (cuid, ouid, (_g(fk, "name") or "").lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    odn = desired_for.get(ouid)
                    ref_node = odn if odn is not None else other
                    ref_key = _rk(D, ref_node)
                    refusals.append(_refusal(
                        "E502", rkey, colname, path,
                        "Cannot change %s: the foreign key %s of %s depends on it, and DuckDB "
                        "can't alter or rebuild a table that a foreign key depends on. Set that "
                        "key's enforcement to test (or remove it from the model), run dmt apply "
                        "--select %s to rebuild %s without it, then plan again."
                        % (rkey, fk_name(other, fk), ref_key, _g(ref_node, "name"), ref_key)))
            if kind == "drop_column":
                for fk in _g(cnode, "foreign_keys") or []:
                    if (_g(fk, "ref_unique_id") or "").lower() == cuid:
                        continue
                    key = (cuid, cuid, (_g(fk, "name") or "").lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    refusals.append(_refusal(
                        "E502", rkey, colname, path,
                        "Cannot drop %s.%s: the table's foreign key %s depends on it, and DuckDB "
                        "can't drop a column of a table that holds a foreign key. Set that key's "
                        "enforcement to test (or remove it from the model) and plan again: %s is "
                        "then rebuilt without the key, and the column dropped with it."
                        % (rkey, colname, fk_name(cnode, fk), rkey)))
    return refusals


def _refusals(D, plan, manifest, catalog, dialect, conn):
    return (_e501(D, plan, manifest, catalog, dialect, conn)
            + _e502(D, plan, manifest, catalog, dialect))


def _print_refusals(refusals):
    for r in refusals:
        prefix = "%s: " % r["path"] if r["path"] else ""
        print("%serror %s: %s" % (prefix, r["code"], r["message"]), file=sys.stderr)


# ---------------------------------------------------------------------------
# Preflight (R-DTASK-011, R-DTASK-012)
# ---------------------------------------------------------------------------

def _preflight(D, plan, manifest, catalog, dialect, conn, sample_size):
    nodes = _g(manifest, "nodes") or {}
    enforcement = _g(plan, "enforcement") or {}
    cons, cols = set(), set()
    for step in _g(plan, "steps") or []:
        uid = _g(step, "unique_id")
        kind = _g(step, "kind")
        modes = _g(enforcement, uid) or {}
        if kind == "add_constraint":
            for reason in _reasons(step):
                name = _g(reason, "constraint")
                if _g(modes, name) == "native":
                    cons.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _reasons(step):
                if _g(_g(reason, "detail") or {}, "nullable") is False:
                    cols.add((uid, _g(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    cons.add((uid, name))
            for col in _g(nodes.get(uid), "columns") or []:
                if not _g(col, "nullable"):
                    cols.add((uid, _g(col, "name")))
    by_key = _catalog_index(D, catalog)
    entities = sorted({uid for uid, _ in cons | cols
                       if _rk(D, nodes[uid]).lower() in by_key})
    tests = D.it.build_tests(manifest, enforcement, dialect, select=entities,
                             include_native=True, repo_root=D.repo_root)
    chosen = []
    for test in tests:
        key = (_g(test, "unique_id"), _g(test, "constraint"))
        if _g(test, "kind") == "not_null":
            if key in cols:
                chosen.append(test)
        elif key in cons:
            chosen.append(test)
    run = D.it.run_tests(chosen, conn, dialect, sample_size=sample_size or 5)
    violated = 0
    for result in _g(run, "results") or []:
        status = _g(result, "status")
        constraint = _g(result, "constraint")
        rkey = _rk(D, nodes[_g(result, "unique_id")])
        if status == "fail":
            violated += 1
            failures = _g(result, "failures")
            verb = "existing row violates" if failures == 1 else "existing rows violate"
            print("Preflight: %s %s %s on %s" % (failures, verb, constraint, rkey))
            for row in _g(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s" % (constraint, rkey, _g(result, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(chosen), violated))
    return violated > 0


# ---------------------------------------------------------------------------
# debug
# ---------------------------------------------------------------------------

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")


def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    env = os.environ.get("DMT_PROFILES_DIR")
    if env:
        return os.path.abspath(env)
    for d in (project_dir, os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")):
        if os.path.isfile(os.path.join(d, "profiles.yml")):
            return d
    return None


def _debug(D, args):
    ctx = _context(D, args)
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    project_dir = _g(ctx, "project_dir")
    print("dmt version: %s" % D.mt.dmt_version())
    print("project: %s" % _g(project, "name"))
    print("project directory: %s" % project_dir)
    print("profiles directory: %s" % _profiles_dir(args, project_dir))
    print("profile: %s" % _g(target, "profile_name"))
    print("target: %s" % _g(target, "target_name"))
    print("  type: %s" % _g(target, "type"))
    print("  schema: %s" % _g(target, "schema"))
    print("  database: %s" % _g(target, "database"))
    print("  credentials:")
    for key, value in (_g(target, "credentials") or {}).items():
        if any(part in key.lower() for part in _SECRET_PARTS):
            value = "***"
        print("    %s: %s" % (key, value))
    sql = "SELECT 1 FROM DUAL" if _g(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = D.cn.connect(target, repo_root=D.repo_root)
        conn.query(sql)
    except Exception as e:  # noqa: BLE001
        print("Connection test: FAILED %s" % (e,))
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------

def _summary_line(plan):
    if not (_g(plan, "steps") or []):
        return "No changes."
    s = _g(plan, "summary") or {}
    return "Plan: %s to add, %s safe, %s destructive" % (
        _g(s, "additive", 0), _g(s, "safe", 0), _g(s, "destructive", 0))


def _write_refused_plan(D, plan, target_dir, refusals):
    os.makedirs(target_dir, exist_ok=True)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    data = {"metadata": D.mt.new_metadata(),
            "project_name": _g(plan, "project_name"),
            "target_name": _g(plan, "target_name"),
            "adapter_type": _g(plan, "adapter_type"),
            "refusals": refusals}
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2))
        f.write("\n")


def _plan_verb(D, args):
    ctx = _context(D, args)
    manifest = _compile(D, ctx)
    if manifest is None:
        return 1
    target = _g(ctx, "target")
    dialect = _g(ctx, "dialect")
    project = _g(ctx, "project")
    target_dir = _g(ctx, "target_dir")
    state = _state(D, args)
    select = _selection(D, args, manifest, state)
    conn = None
    try:
        if args.offline:
            catalog = D.mt.Manifest(metadata=D.mt.new_metadata(),
                                    adapter_type=_g(target, "type"))
            previous = state
        else:
            conn = D.cn.connect(target, repo_root=D.repo_root)
            catalog = _introspect(D, conn, dialect, manifest, target)
            if args.state:
                previous = state
            else:
                previous = D.de.read_previous(conn, dialect, _audit_schema(ctx),
                                              _g(project, "name"), _g(target, "target_name"),
                                              repo_root=D.repo_root)
        try:
            plan = D.mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                             repo_root=D.repo_root)
        except D.mp.PlanError as e:
            _print_plan_error(e)
            return 1
        if not args.offline:
            refusals = _refusals(D, plan, manifest, catalog, dialect, conn)
            if refusals:
                _print_refusals(refusals)
                _write_refused_plan(D, plan, target_dir, refusals)
                return 2
        D.mp.write_plan(plan, target_dir)
        text = D.mp.render_sql(plan)
        if text:
            print(text.rstrip("\n"))
        for warning in _g(plan, "warnings") or []:
            print("Warning: %s" % (warning,))
        print(_summary_line(plan))
        if args.preflight and _preflight(D, plan, manifest, catalog, dialect, conn,
                                         args.sample_size):
            return 1
        if args.detailed_exitcode and (_g(plan, "steps") or []):
            return 2
        return 0
    finally:
        if conn is not None:
            conn.close()


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def _sql_name(dialect, name, placeholder):
    if not name:
        return placeholder
    if dialect.fold_identifier(name) != name:
        return '"' + name.replace('"', '""') + '"'
    return dialect.quote_identifier(name)


_SCHEMA_RE = re.compile(r'permission denied for schema\s+(?:"((?:[^"]|"")*)"|(\S+))', re.IGNORECASE)


def _print_rights_hint(message, target, dialect):
    low = (message or "").lower()
    role = _sql_name(dialect, _g(_g(target, "credentials") or {}, "user"), "<role>")
    if "permission denied for database" in low:
        db = _sql_name(dialect, _g(target, "database"), "<database>")
        print("the role needs the CREATE right on database %s to create a schema: an "
              "administrator can run GRANT CREATE ON DATABASE %s TO %s, or create the schema "
              "first, after which dmt leaves it alone" % (db, db, role))
        return
    m = _SCHEMA_RE.search(message or "")
    if m:
        raw = m.group(1).replace('""', '"') if m.group(1) is not None else m.group(2)
        schema = _sql_name(dialect, raw, "<schema>")
        print("the role needs CREATE and USAGE on schema %s: an administrator can run "
              "GRANT CREATE, USAGE ON SCHEMA %s TO %s" % (schema, schema, role))


_EXT_RE = re.compile(r'CREATE\s+EXTENSION\s+(?:IF\s+NOT\s+EXISTS\s+)?("?)([^"\s]+)\1', re.IGNORECASE)


def _extension_name(result):
    m = _EXT_RE.search(_g(result, "sql") or "")
    if m:
        return m.group(2)
    return (_g(result, "description") or "").split(" ")[-1]


def _group_status(group, by_index):
    statuses = [_g(by_index.get(_g(s, "index")), "status") for s in _g(group, "steps") or []]
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


_TEMPLATE_RE = re.compile(r"\{[{%#]")


def _template_escape(line):
    return _TEMPLATE_RE.sub(lambda m: "{{ '" + m.group(0) + "' }}", line)


def _default_hint(group):
    for step in _g(group, "steps") or []:
        for reason in _reasons(step):
            if _g(reason, "kind") != "alter_column_default":
                continue
            detail = _g(reason, "detail") or {}
            if _g(detail, "sql") is True and _g(detail, "from") is not None:
                q = json.dumps(_g(detail, "from"), ensure_ascii=False)
                return _template_escape("    write in the model: default: {sql: %s}" % q)
    return None


def _refuse_apply(D, target_dir, started):
    _write_run_results(D, target_dir, "apply", "refused", [], started)
    return 2


def _apply_verb(D, args):
    started = time.monotonic()
    ctx = _context(D, args)
    manifest = _compile(D, ctx)
    if manifest is None:
        return 1
    target = _g(ctx, "target")
    dialect = _g(ctx, "dialect")
    project = _g(ctx, "project")
    target_dir = _g(ctx, "target_dir")
    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            saved_data = json.load(f)
        if "refusals" in saved_data:
            _print_refusals(saved_data["refusals"])
            return _refuse_apply(D, target_dir, started)
    state = _state(D, args)
    select = _selection(D, args, manifest, state)
    audit_schema = _audit_schema(ctx)
    conn = D.cn.connect(target, repo_root=D.repo_root)
    try:
        catalog = _introspect(D, conn, dialect, manifest, target)
        if args.state:
            previous = state
        else:
            previous = D.de.read_previous(conn, dialect, audit_schema, _g(project, "name"),
                                          _g(target, "target_name"), repo_root=D.repo_root)
        try:
            plan = D.mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                             repo_root=D.repo_root)
        except D.mp.PlanError as e:
            _print_plan_error(e)
            return 1
        refusals = _refusals(D, plan, manifest, catalog, dialect, conn)
        if refusals:
            _print_refusals(refusals)
            return _refuse_apply(D, target_dir, started)
        if args.plan:
            saved = D.mp.read_plan(args.plan)
            saved_sql = [_g(s, "sql") for s in _g(saved, "steps") or []]
            fresh_sql = [_g(s, "sql") for s in _g(plan, "steps") or []]
            if saved_sql != fresh_sql:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return _refuse_apply(D, target_dir, started)
            plan = saved
        if args.preflight and _preflight(D, plan, manifest, catalog, dialect, conn,
                                         args.sample_size):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            return _refuse_apply(D, target_dir, started)
        try:
            result = D.de.apply(plan, conn, dialect, manifest=manifest, audit_schema=audit_schema,
                                allow_destructive=args.allow_destructive,
                                hooks_start=_g(project, "on_apply_start"),
                                hooks_end=_g(project, "on_apply_end"),
                                break_lock=args.break_lock, repo_root=D.repo_root)
        except Exception as e:  # noqa: BLE001
            if any(name in _REFUSED for name in _class_names(e)):
                print("error: %s" % (e,), file=sys.stderr)
                return _refuse_apply(D, target_dir, started)
            _print_rights_hint(str(e), target, dialect)
            raise
        step_results = _g(result, "steps") or []
        by_index = {_g(r, "index"): r for r in step_results}
        steps = _g(plan, "steps") or []
        groups = D.mp.group_steps(steps)
        statuses = []
        for group in groups:
            status = _group_status(group, by_index)
            statuses.append(status)
            print("%s %s %s" % (_g(group, "label"), status, _g(group, "description")))
        status = _g(result, "status")
        records = [{"index": _g(r, "index"), "kind": _g(r, "kind"),
                    "unique_id": _g(r, "unique_id"), "status": _g(r, "status"),
                    "message": _g(r, "message"), "duration_ms": _g(r, "duration_ms"),
                    "sql": _g(r, "sql")} for r in step_results]
        code = 0
        if status == "success":
            print("Apply complete: %d change(s)" % len(groups))
        elif status == "partial":
            validate = [s for g, s in zip(groups, statuses)
                        if _g((_g(g, "steps") or [None])[0], "phase") == "validate"]
            failed = [s for s in validate if s != "success"]
            print("Apply partly complete: %d of %d constraint validation(s) failed; those "
                  "constraints are in place but existing rows were not checked"
                  % (len(failed), len(validate)))
            code = 1
        else:
            failed = next((r for r in step_results if _g(r, "status") == "error"), None)
            message = _g(failed, "message") or ""
            print("Apply failed at step %s: %s" % (_g(failed, "index"), message))
            low = message.lower()
            if (_g(failed, "kind") == "create_extension" and "permission denied" in low
                    and "permission denied for database" not in low):
                name = _extension_name(failed)
                print("could not create extension %s: the role needs the right to create it, or "
                      "an administrator can run CREATE EXTENSION %s first, after which dmt "
                      "leaves it alone" % (name, name))
            _print_rights_hint(message, target, dialect)
            code = 1
        if status == "success" and steps and not args.skip_convergence_check:
            catalog2 = _introspect(D, conn, dialect, manifest, target)
            fresh = D.mp.plan(manifest, catalog2, dialect, previous=manifest, select=select,
                              repo_root=D.repo_root)
            scope = " for the selected entities" if (args.select or args.exclude) else ""
            fresh_steps = _g(fresh, "steps") or []
            if fresh_steps:
                fresh_groups = D.mp.group_steps(fresh_steps)
                print("Apply did not converge: a fresh plan%s still has %d change(s):"
                      % (scope, len(fresh_groups)))
                for group in fresh_groups:
                    print("  %s %s" % (_g(group, "label"), _g(group, "description")))
                    hint = _default_hint(group)
                    if hint is not None:
                        print(hint)
                status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan%s has no changes." % scope)
        _write_run_results(D, target_dir, "apply", status, records, started)
        return code
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# test
# ---------------------------------------------------------------------------

def _modes(D, manifest, dialect, select):
    caps = _g(dialect, "capabilities")
    chosen = set(select) if select is not None else None
    modes = {}
    for uid, node in (_g(manifest, "nodes") or {}).items():
        if _g(node, "resource_type") != "entity":
            continue
        if chosen is not None and uid not in chosen:
            continue
        modes[uid] = _g(D.da.resolve_enforcement(node, caps, strict=False), "modes")
    return modes


def _test_verb(D, args):
    started = time.monotonic()
    ctx = _context(D, args)
    manifest = _compile(D, ctx)
    if manifest is None:
        return 1
    target = _g(ctx, "target")
    dialect = _g(ctx, "dialect")
    state = _state(D, args)
    select = _selection(D, args, manifest, state)
    modes = _modes(D, manifest, dialect, select)
    conn = D.cn.connect(target, repo_root=D.repo_root)
    try:
        catalog = _introspect(D, conn, dialect, manifest, target)
        aligned_manifest, aligned_dialect = D.da.align_names(manifest, catalog, dialect)
        tests = D.it.build_tests(aligned_manifest, modes, aligned_dialect, select=select,
                                 include_native=args.all, repo_root=D.repo_root)
        run = D.it.run_tests(tests, conn, aligned_dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _g(run, "results") or []
    for r in results:
        status = _g(r, "status")
        if status == "pass":
            print("PASS %s" % _g(r, "name"))
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (_g(r, "name"), _g(r, "failures")))
        else:
            print("ERROR %s: %s" % (_g(r, "name"), _g(r, "message")))
    summary = _g(run, "summary") or {}
    print("Tests: %s passed, %s failed, %s errored" % (
        _g(summary, "pass", 0), _g(summary, "fail", 0), _g(summary, "error", 0)))
    status = _g(run, "status")
    _write_run_results(D, _g(ctx, "target_dir"), "test", status,
                       [_as_dict(r) for r in results], started)
    return 1 if status == "fail" else 0


def _fixtures_verb(D, args):
    started = time.monotonic()
    ctx = _context(D, args)
    manifest = _compile(D, ctx)
    if manifest is None:
        return 1
    target = _g(ctx, "target")
    dialect = _g(ctx, "dialect")
    state = _state(D, args)
    select = _selection(D, args, manifest, state)
    modes = _modes(D, manifest, dialect, select)
    try:
        fixtures = D.cf.load_fixtures(_g(ctx, "project_dir"),
                                      _g(_g(ctx, "project"), "fixture_paths"), manifest)
    except D.cf.FixtureError as e:
        for message in e.messages:
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = D.cn.connect(target, repo_root=D.repo_root)
    try:
        run = D.cf.run_fixtures(fixtures, manifest, modes, conn, dialect, select=select,
                                repo_root=D.repo_root)
    finally:
        conn.close()
    results = _g(run, "results") or []
    for r in results:
        status = _g(r, "status")
        if status == "pass":
            print("PASS %s (%s)" % (_g(r, "name"), _g(r, "message")))
        elif status == "fail":
            print("FAIL %s: %s" % (_g(r, "name"), _g(r, "message")))
        else:
            print("ERROR %s: %s" % (_g(r, "name"), _g(r, "message")))
    summary = _g(run, "summary") or {}
    print("Fixtures: %s passed, %s failed, %s errored" % (
        _g(summary, "pass", 0), _g(summary, "fail", 0), _g(summary, "error", 0)))
    status = _g(run, "status")
    _write_run_results(D, _g(ctx, "target_dir"), "test", status,
                       [_as_dict(r) for r in results], started)
    return 1 if status == "fail" else 0


# ---------------------------------------------------------------------------
# unlock
# ---------------------------------------------------------------------------

def _unlock_verb(D, args):
    ctx = _context(D, args)
    target = _g(ctx, "target")
    dialect = _g(ctx, "dialect")
    conn = D.cn.connect(target, repo_root=D.repo_root)
    try:
        n = D.de.release_lock(conn, dialect, _audit_schema(ctx), _g(_g(ctx, "project"), "name"),
                              _g(target, "target_name"), repo_root=D.repo_root)
    finally:
        conn.close()
    print("Released %s lock(s)" % (n,))
    return 0
