"""dmt verbs that touch a warehouse: debug, plan, apply, test, unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")
USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"
SECRET_KEYS = {"password", "private_key_passphrase", "token", "client_secret",
               "keyfile_json", "dsn"}

_SLUGS = {
    "catalog_introspector": "catalog-introspector",
    "compile_task": "compile-task",
    "connectors": "connectors",
    "constraint_fixtures": "constraint-fixtures",
    "deploy_executor": "deploy-executor",
    "dialect_core": "dialect-core",
    "integrity_tests": "integrity-tests",
    "manifest_types": "manifest-types",
    "migration_planner": "migration-planner",
    "selector_engine": "selector-engine",
    "state_compare": "state-compare",
}

_ACTIVE_ROOT = None


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _m(name, repo_root):
    slug = _SLUGS[name]
    base = None
    if repo_root:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, name + ".py")
        search = None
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


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(x):
    if isinstance(x, dict):
        return dict(x)
    return dataclasses.asdict(x)


# ---------------------------------------------------------------- arguments

class _UsageError(Exception):
    pass


class _HelpExit(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _HelpExit(status)


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", nargs="+", action="extend",
                       default=None, metavar="S",
                       help="Include the entities these selectors match (repeatable)")
        p.add_argument("--exclude", dest="exclude", nargs="+", action="extend",
                       default=None, metavar="S",
                       help="Leave out the entities these selectors match (repeatable)")
        p.add_argument("--state", dest="state", metavar="DIR",
                       help="Read the previous manifest from DIR/manifest.json instead of the audit table")
    if verb == "plan":
        p.add_argument("--offline", action="store_true",
                       help="Plan against an empty catalog without connecting")
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode", action="store_true",
                       help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)")
    if verb == "apply":
        p.add_argument("--allow-destructive", dest="allow_destructive", action="store_true",
                       help="Allow steps that drop or rebuild objects or narrow types")
        p.add_argument("--plan", dest="plan_file", metavar="FILE",
                       help="Apply this saved plan.json, refused when it is stale")
        p.add_argument("--break-lock", dest="break_lock", action="store_true",
                       help="Release a stale deploy lock before applying")
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check",
                       action="store_true",
                       help="Do not re-plan after a successful apply to confirm nothing is left to change")
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true",
                       help="Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do")
    if verb == "test":
        p.add_argument("--all", dest="all", action="store_true",
                       help="Also test constraints the target enforces natively, and NOT NULL columns")
        p.add_argument("--fixtures", action="store_true",
                       help="Run the project's constraint fixtures instead of the integrity tests")
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int,
                       default=None, metavar="N",
                       help="Violating rows to report per failing test (default: 5)")
    return p


# ---------------------------------------------------------------- library

def run_results(command, status, results, elapsed_seconds):
    mt = _m("manifest_types", _ACTIVE_ROOT)
    return {"metadata": mt.new_metadata(), "command": command, "status": status,
            "elapsed_seconds": elapsed_seconds, "results": results}


def _write_results(target_dir, data):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")


def main(argv, *, repo_root=None):
    global _ACTIVE_ROOT
    saved = _ACTIVE_ROOT
    _ACTIVE_ROOT = repo_root
    try:
        return _main(list(argv), repo_root)
    finally:
        _ACTIVE_ROOT = saved


def _main(argv, root):
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(USAGE)
        return 3
    verb = argv[0]
    try:
        ct = _m("compile_task", root)
        parser = _build_parser(verb, ct)
        try:
            args = parser.parse_args(argv[1:])
        except _UsageError as e:
            parser.print_usage(sys.stderr)
            sys.stderr.write("%s: error: %s\n" % (parser.prog, e))
            return 3
        except _HelpExit:
            return 0
        if verb == "plan" and args.preflight and args.offline:
            print("--preflight needs a connection; it cannot be combined with --offline",
                  file=sys.stderr)
            return 3
        return _HANDLERS[verb](args, ct, root)
    except Exception as e:
        names = {c.__name__ for c in type(e).__mro__}
        print("error: %s" % (e,), file=sys.stderr)
        if names & {"ConfigError", "SelectorError"}:
            return 3
        if "ConnectionFailed" in names:
            return 4
        if names & {"PolicyRefused", "LockHeld"}:
            return 2
        return 1


# ---------------------------------------------------------------- helpers

def _compile(ct, ctx, root):
    outcome = ct.compile_context(ctx, repo_root=root)
    if not _get(outcome, "ok"):
        ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
        return None
    return _get(outcome, "manifest")


def _load_state(args, root):
    if args.state:
        return _m("state_compare", root).load_state(args.state, repo_root=root)
    return None


def _selection(args, manifest, state_prev, root):
    if args.select or args.exclude:
        return _m("selector_engine", root).select(
            manifest, args.select, args.exclude, previous=state_prev, repo_root=root)
    return None


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults")
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _introspect(conn, dialect, manifest, target, root):
    ci = _m("catalog_introspector", root)
    return ci.introspect(conn, dialect, ci.schemas_for(manifest, extra=[]),
                         database=_get(target, "database"), repo_root=root)


def _previous(args, state_prev, conn, ctx, root):
    if args.state:
        return state_prev
    return _m("deploy_executor", root).read_previous(
        conn, _get(ctx, "dialect"), _audit_schema(ctx),
        _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
        repo_root=root)


def _print_plan_error(e):
    for message in _get(e, "messages"):
        print(message, file=sys.stderr)


def _refuse_required_columns(plan, manifest, catalog, conn, dialect, root):
    mt = _m("manifest_types", root)
    nodes = _get(manifest, "nodes")
    steps = _get(plan, "steps")
    renamed = {_get(s, "unique_id") for s in steps if _get(s, "kind") == "rename_table"}
    by_key = {mt.relation_key(n).lower(): n for n in _get(catalog, "nodes").values()}
    has_rows = {}
    refused = []
    for step in steps:
        uid = _get(step, "unique_id")
        for reason in _get(step, "reasons"):
            if _get(reason, "kind") != "add_column":
                continue
            if not _get(_get(reason, "detail"), "requires_empty_table"):
                continue
            node = nodes[uid]
            name = _get(reason, "column")
            column = next(c for c in _get(node, "columns")
                          if _get(c, "name").lower() == name.lower())
            if _get(column, "identity"):
                continue
            key = mt.relation_key(node)
            old_key = key
            if uid in renamed:
                old_key = key.rsplit(".", 1)[0] + "." + _get(node, "renamed_from")
            old_key = old_key.lower()
            if old_key not in has_rows:
                rel = dialect.relation(by_key[old_key])
                rows = conn.query(dialect.limit_query("SELECT 1 AS dmt_row FROM %s" % rel, 1))
                has_rows[old_key] = bool(rows)
            if has_rows[old_key]:
                refused.append(
                    "Cannot add %s.%s: the table has rows, and the column is not nullable "
                    "and has no default. Give it a default, or add it as nullable, fill it, "
                    "and then set nullable: false." % (key, name))
    for message in refused:
        print(message, file=sys.stderr)
    return bool(refused)


def _preflight(plan, manifest, catalog, conn, dialect, sample_size, root):
    mt = _m("manifest_types", root)
    it = _m("integrity_tests", root)
    nodes = _get(manifest, "nodes")
    enforcement = _get(plan, "enforcement")
    targets = set()
    for step in _get(plan, "steps"):
        kind = _get(step, "kind")
        uid = _get(step, "unique_id")
        if kind == "add_constraint":
            for reason in _get(step, "reasons"):
                name = _get(reason, "constraint")
                if _get(_get(enforcement, uid), name) == "native":
                    targets.add((uid, name, False))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons"):
                if _get(_get(reason, "detail"), "nullable") is False:
                    targets.add((uid, _get(reason, "column"), True))
        elif kind == "rebuild_table":
            for name, mode in _get(enforcement, uid).items():
                if mode == "native":
                    targets.add((uid, name, False))
            for col in _get(nodes[uid], "columns"):
                if not _get(col, "nullable"):
                    targets.add((uid, _get(col, "name"), True))
    catalog_keys = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    entities = sorted({t[0] for t in targets
                       if mt.relation_key(nodes[t[0]]).lower() in catalog_keys})
    tests = it.build_tests(manifest, enforcement, dialect, select=entities,
                           include_native=True, repo_root=root)
    chosen = [t for t in tests
              if (_get(t, "unique_id"), _get(t, "constraint"),
                  _get(t, "kind") == "not_null") in targets]
    run = it.run_tests(chosen, conn, dialect, sample_size=sample_size or 5)
    violated = 0
    for r in _get(run, "results"):
        status = _get(r, "status")
        rel = mt.relation_key(nodes[_get(r, "unique_id")])
        if status == "fail":
            violated += 1
            print("Preflight: %s existing rows violate %s on %s"
                  % (_get(r, "failures"), _get(r, "constraint"), rel))
            for row in _get(r, "sample"):
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s"
                  % (_get(r, "constraint"), rel, _get(r, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(chosen), violated))
    return violated > 0


def _group_status(group, by_index):
    statuses = [by_index[_get(s, "index")] for s in _get(group, "steps")]
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _profiles_dir(args, project_dir):
    candidates = [getattr(args, "profiles_dir", None), os.environ.get("DMT_PROFILES_DIR"),
                  project_dir, os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "profiles.yml")):
            return os.path.abspath(c)
    return None


# ---------------------------------------------------------------- verbs

def _cmd_debug(args, ct, root):
    mt = _m("manifest_types", root)
    cn = _m("connectors", root)
    ctx = ct.build_context(args, repo_root=root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    print("dmt version: %s" % mt.dmt_version())
    print("Project: %s (%s)" % (_get(project, "name"), project_dir))
    print("Profiles directory: %s" % _profiles_dir(args, project_dir))
    print("Profile: %s" % _get(target, "profile_name"))
    print("Target: %s" % _get(target, "target_name"))
    print("  type: %s" % _get(target, "type"))
    print("  schema: %s" % _get(target, "schema"))
    print("  database: %s" % _get(target, "database"))
    print("  credentials:")
    for key, value in _get(target, "credentials").items():
        print("    %s: %s" % (key, "***" if key in SECRET_KEYS else value))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = cn.connect(target, repo_root=root)
        conn.query(sql)
    except Exception as e:
        print("Connection test: FAILED %s" % (e,))
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, ct, root):
    mt = _m("manifest_types", root)
    mp = _m("migration_planner", root)
    ctx = ct.build_context(args, repo_root=root)
    manifest = _compile(ct, ctx, root)
    if manifest is None:
        return 1
    state_prev = _load_state(args, root)
    sel = _selection(args, manifest, state_prev, root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    conn = None
    try:
        if args.offline:
            catalog = mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                                  target_name=_get(target, "target_name"),
                                  adapter_type=_get(target, "type"))
            previous = state_prev
        else:
            conn = _m("connectors", root).connect(target, repo_root=root)
            catalog = _introspect(conn, dialect, manifest, target, root)
            previous = _previous(args, state_prev, conn, ctx, root)
        try:
            p = mp.plan(manifest, catalog, dialect, previous=previous, select=sel,
                        repo_root=root)
        except mp.PlanError as e:
            _print_plan_error(e)
            return 1
        if conn is not None and _refuse_required_columns(p, manifest, catalog, conn,
                                                         dialect, root):
            return 1
        mp.write_plan(p, _get(ctx, "target_dir"))
        sql = mp.render_sql(p)
        if sql:
            sys.stdout.write(sql if sql.endswith("\n") else sql + "\n")
        for warning in _get(p, "warnings"):
            print("Warning: %s" % warning)
        steps = _get(p, "steps")
        if steps:
            summary = _get(p, "summary")
            print("Plan: %s to add, %s safe, %s destructive"
                  % (summary["additive"], summary["safe"], summary["destructive"]))
        else:
            print("No changes.")
        if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                         args.sample_size, root):
            return 1
        if args.detailed_exitcode:
            return 2 if steps else 0
        return 0
    finally:
        if conn is not None:
            conn.close()


def _cmd_apply(args, ct, root):
    start = time.monotonic()
    mp = _m("migration_planner", root)
    de = _m("deploy_executor", root)
    ctx = ct.build_context(args, repo_root=root)
    manifest = _compile(ct, ctx, root)
    if manifest is None:
        return 1
    state_prev = _load_state(args, root)
    sel = _selection(args, manifest, state_prev, root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")

    def refused():
        _write_results(target_dir, run_results("apply", "refused", [],
                                               time.monotonic() - start))
        return 2

    conn = _m("connectors", root).connect(target, repo_root=root)
    try:
        catalog = _introspect(conn, dialect, manifest, target, root)
        previous = _previous(args, state_prev, conn, ctx, root)
        try:
            p = mp.plan(manifest, catalog, dialect, previous=previous, select=sel,
                        repo_root=root)
        except mp.PlanError as e:
            _print_plan_error(e)
            return 1
        if _refuse_required_columns(p, manifest, catalog, conn, dialect, root):
            return refused()
        if args.plan_file:
            saved = mp.read_plan(args.plan_file)
            if [_get(s, "sql") for s in _get(saved, "steps")] != \
                    [_get(s, "sql") for s in _get(p, "steps")]:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return refused()
            p = saved
        if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                         args.sample_size, root):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            return refused()
        try:
            result = de.apply(p, conn, dialect, manifest=manifest,
                              audit_schema=_audit_schema(ctx),
                              allow_destructive=args.allow_destructive,
                              hooks_start=_get(project, "on_apply_start"),
                              hooks_end=_get(project, "on_apply_end"),
                              break_lock=args.break_lock, repo_root=root)
        except (de.PolicyRefused, de.LockHeld) as e:
            print(str(e), file=sys.stderr)
            return refused()
        status = _get(result, "status")
        step_results = _get(result, "steps")
        by_index = {_get(s, "index"): _get(s, "status") for s in step_results}
        groups = mp.group_steps(_get(p, "steps"))
        group_statuses = []
        for g in groups:
            gs = _group_status(g, by_index)
            group_statuses.append(gs)
            print("%s %s %s" % (_get(g, "label"), gs, _get(g, "description")))
        if status == "success":
            print("Apply complete: %d change(s)" % len(groups))
        elif status == "partial":
            validate = [gs for g, gs in zip(groups, group_statuses)
                        if _get(_get(g, "steps")[0], "phase") == "validate"]
            failed = sum(1 for gs in validate if gs != "success")
            print("Apply partly complete: %d of %d constraint validation(s) failed; "
                  "those constraints are in place but existing rows were not checked"
                  % (failed, len(validate)))
        else:
            failed_step = [s for s in step_results if _get(s, "status") == "error"][0]
            print("Apply failed at step %s: %s"
                  % (_get(failed_step, "index"), _get(failed_step, "message")))
        results = [{"index": _get(s, "index"), "kind": _get(s, "kind"),
                    "unique_id": _get(s, "unique_id"), "status": _get(s, "status"),
                    "message": _get(s, "message"), "duration_ms": _get(s, "duration_ms"),
                    "sql": _get(s, "sql")} for s in step_results]
        _write_results(target_dir, run_results("apply", status, results,
                                               time.monotonic() - start))
        if status != "success":
            return 1
        if _get(p, "steps") and not args.skip_convergence_check:
            catalog2 = _introspect(conn, dialect, manifest, target, root)
            fresh = mp.plan(manifest, catalog2, dialect, previous=manifest, select=sel,
                            repo_root=root)
            fresh_steps = _get(fresh, "steps")
            if fresh_steps:
                fresh_groups = mp.group_steps(fresh_steps)
                print("Apply did not converge: a fresh plan still has %d change(s):"
                      % len(fresh_groups))
                for g in fresh_groups:
                    print("  %s %s" % (_get(g, "label"), _get(g, "description")))
                _write_results(target_dir, run_results("apply", "not_converged", results,
                                                       time.monotonic() - start))
                return 1
            print("Converged: a fresh plan has no changes.")
        return 0
    finally:
        conn.close()


def _cmd_test(args, ct, root):
    start = time.monotonic()
    dc = _m("dialect_core", root)
    ctx = ct.build_context(args, repo_root=root)
    manifest = _compile(ct, ctx, root)
    if manifest is None:
        return 1
    state_prev = _load_state(args, root)
    sel = _selection(args, manifest, state_prev, root)
    dialect = _get(ctx, "dialect")
    target = _get(ctx, "target")
    caps = _get(dialect, "capabilities")
    modes = {}
    for uid, node in _get(manifest, "nodes").items():
        if _get(node, "resource_type") == "entity" and (sel is None or uid in sel):
            modes[uid] = _get(dc.resolve_enforcement(node, caps, strict=False), "modes")
    if args.fixtures:
        return _run_fixtures(ctx, manifest, modes, sel, target, dialect, start, root)
    it = _m("integrity_tests", root)
    tests = it.build_tests(manifest, modes, dialect, select=sel, include_native=args.all,
                           repo_root=root)
    conn = _m("connectors", root).connect(target, repo_root=root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    for r in _get(run, "results"):
        status = _get(r, "status")
        name = _get(r, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(r, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(r, "message")))
    summary = _get(run, "summary")
    print("Tests: %s passed, %s failed, %s errored"
          % (summary["pass"], summary["fail"], summary["error"]))
    run_status = _get(run, "status")
    _write_results(_get(ctx, "target_dir"),
                   run_results("test", run_status,
                               [_as_dict(r) for r in _get(run, "results")],
                               time.monotonic() - start))
    return 1 if run_status == "fail" else 0


def _run_fixtures(ctx, manifest, modes, sel, target, dialect, start, root):
    cf = _m("constraint_fixtures", root)
    project = _get(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_get(ctx, "project_dir"),
                                    _get(project, "fixture_paths"), manifest)
    except cf.FixtureError as e:
        for message in _get(e, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _m("connectors", root).connect(target, repo_root=root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, dialect, select=sel,
                              repo_root=root)
    finally:
        conn.close()
    for r in _get(run, "results"):
        status = _get(r, "status")
        name = _get(r, "name")
        message = _get(r, "message")
        if status == "pass":
            print("PASS %s (%s)" % (name, message))
        elif status == "fail":
            print("FAIL %s: %s" % (name, message))
        else:
            print("ERROR %s: %s" % (name, message))
    summary = _get(run, "summary")
    print("Fixtures: %s passed, %s failed, %s errored"
          % (summary["pass"], summary["fail"], summary["error"]))
    run_status = _get(run, "status")
    _write_results(_get(ctx, "target_dir"),
                   run_results("test", run_status,
                               [_as_dict(r) for r in _get(run, "results")],
                               time.monotonic() - start))
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, ct, root):
    de = _m("deploy_executor", root)
    ctx = ct.build_context(args, repo_root=root)
    target = _get(ctx, "target")
    conn = _m("connectors", root).connect(target, repo_root=root)
    try:
        n = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(_get(ctx, "project"), "name"),
                            _get(target, "target_name"), repo_root=root)
    finally:
        conn.close()
    print("Released %s lock(s)" % n)
    return 0


_HANDLERS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}
