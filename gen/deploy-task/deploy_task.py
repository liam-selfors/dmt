"""dmt deploy task: the verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import copy
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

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

_EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")

_FK_BLOCKED = {
    "rebuild_table",
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

_H_SELECT = "Include the entities these selectors match (repeatable)"
_H_EXCLUDE = "Leave out the entities these selectors match (repeatable)"
_H_STATE = "Read the previous manifest from DIR/manifest.json instead of the audit table"
_H_OFFLINE = "Plan against an empty catalog without connecting"
_H_DETAILED = "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)"
_H_PREFLIGHT = ("Count existing rows that violate each constraint the plan would enforce, "
                "and stop before applying if any do")
_H_SKIP_CONV = "Do not re-plan after a successful apply to confirm nothing is left to change"
_H_ALLOW_DESTRUCTIVE = "Allow steps that drop or rebuild objects or narrow types"
_H_PLAN = "Apply this saved plan.json, refused when it is stale"
_H_BREAK_LOCK = "Release a stale deploy lock before applying"
_H_ALL = "Also test constraints the target enforces natively, and NOT NULL columns"
_H_SAMPLE = "Violating rows to report per failing test (default: 5)"
_H_FIXTURES = "Run the project's constraint fixtures instead of the integrity tests"

_PREFLIGHT_OFFLINE = "--preflight needs a connection; it cannot be combined with --offline"


# --------------------------------------------------------------------------- helpers


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(slug, name, repo_root):
    d = os.path.join(repo_root, "gen", slug) if repo_root else None
    if d is None or not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(d, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) \
            and os.path.realpath(existing.__file__) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _dep(name, repo_root):
    return _load(_SLUGS[name], name, repo_root)


def _as_dict(value):
    if isinstance(value, dict):
        return value
    return dataclasses.asdict(value)


def _flatten(groups):
    return [v for group in (groups or []) for v in group]


def _find_column(node, name):
    return next((c for c in _get(node, "columns") if _get(c, "name").lower() == name.lower()), None)


# --------------------------------------------------------------------------- run results


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


def _write_run_results(target_dir, command, status, results, started, repo_root):
    data = _run_results(command, status, results, time.monotonic() - started, repo_root)
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")


# --------------------------------------------------------------------------- argument parsing


class _ParserError(Exception):
    pass


class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _ParserError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer")
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", nargs="+", action="append",
                       metavar="S", help=_H_SELECT)
        p.add_argument("--exclude", dest="exclude", nargs="+", action="append",
                       metavar="S", help=_H_EXCLUDE)
    if verb in ("plan", "apply"):
        p.add_argument("--state", dest="state", metavar="DIR", help=_H_STATE)
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_H_OFFLINE)
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode", action="store_true",
                       help=_H_DETAILED)
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_H_PREFLIGHT)
    if verb == "apply":
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check",
                       action="store_true", help=_H_SKIP_CONV)
        p.add_argument("--allow-destructive", dest="allow_destructive", action="store_true",
                       help=_H_ALLOW_DESTRUCTIVE)
        p.add_argument("--plan", dest="plan_file", metavar="FILE", help=_H_PLAN)
        p.add_argument("--break-lock", dest="break_lock", action="store_true",
                       help=_H_BREAK_LOCK)
    if verb == "test":
        p.add_argument("--all", dest="all_tests", action="store_true", help=_H_ALL)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int, metavar="N",
                       help=_H_SAMPLE)
    if verb == "test":
        p.add_argument("--fixtures", action="store_true", help=_H_FIXTURES)
    return p


# --------------------------------------------------------------------------- shared steps


def _compile(ctx, repo_root):
    ct = _dep("compile_task", repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
        return None
    return _get(outcome, "manifest")


def _load_state(args, repo_root):
    state = getattr(args, "state", None)
    if state:
        return _dep("state_compare", repo_root).load_state(state, repo_root=repo_root)
    return None


def _selection(args, manifest, previous, repo_root):
    select = _flatten(args.select)
    exclude = _flatten(args.exclude)
    if not (select or exclude):
        return None
    se = _dep("selector_engine", repo_root)
    return se.select(manifest, select or None, exclude or None, previous=previous,
                     repo_root=repo_root)


def _audit_schema(ctx):
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    return _get(_get(project, "defaults"), "audit_schema") or _get(target, "schema")


def _introspect(conn, ctx, manifest, repo_root):
    ci = _dep("catalog_introspector", repo_root)
    target = _get(ctx, "target")
    return ci.introspect(conn, _get(ctx, "dialect"), ci.schemas_for(manifest, extra=[]),
                         database=_get(target, "database"), repo_root=repo_root)


def _previous(args, state, conn, ctx, repo_root):
    if getattr(args, "state", None):
        return state
    de = _dep("deploy_executor", repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    return de.read_previous(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(project, "name"), _get(target, "target_name"),
                            repo_root=repo_root)


def _print_plan_error(exc):
    for message in _get(exc, "messages", []):
        print(message, file=sys.stderr)


def _escape_template(text):
    return re.sub(r"\{([{%#])", lambda m: "{{ '{" + m.group(1) + "' }}", text)


# --------------------------------------------------------------------------- refusals (R-015, R-016)


class _Lookup:
    def __init__(self, manifest, catalog, mt):
        self.mt = mt
        self.nodes = _get(manifest, "nodes")
        self.cat_nodes = _get(catalog, "nodes")
        self.by_key = {mt.relation_key(n).lower(): n for n in self.cat_nodes.values()}

    def key(self, node):
        key = self.mt.relation_key(node).lower()
        old = _get(node, "renamed_from")
        if key not in self.by_key and old:
            key = key.rsplit(".", 1)[0] + "." + old.lower()
        return key


def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column, "path": path,
            "message": message}


def _e501(p, manifest, catalog, conn, dialect, lk, repo_root):
    mt = lk.mt
    seen = set()
    candidates = []
    for step in _get(p, "steps"):
        uid = _get(step, "unique_id")
        for r in _get(step, "reasons"):
            if _get(r, "kind") != "add_column" \
                    or not _get(_get(r, "detail"), "requires_empty_table"):
                continue
            column = _get(r, "column")
            key = (uid, column)
            if key in seen:
                continue
            seen.add(key)
            node = lk.nodes[uid]
            if _get(_find_column(node, column), "identity", False):
                continue
            candidates.append((node, column))
    if not candidates:
        return []
    dc = _dep("dialect_core", repo_root)
    aligned = dc.align_names(manifest, catalog, dialect)
    adialect = aligned[1]
    has_rows = {}
    out = []
    for node, column in candidates:
        ckey = lk.key(node)
        if ckey not in has_rows:
            relation = adialect.relation(lk.by_key[ckey])
            sql = adialect.limit_query("SELECT 1 AS dmt_row FROM " + relation, 1)
            has_rows[ckey] = bool(conn.query(sql))
        if has_rows[ckey]:
            rk = mt.relation_key(node)
            out.append(_refusal(
                "E501", rk, column, _get(node, "original_file_path"),
                f"Cannot add {rk}.{column}: the table has rows, and the column is not nullable "
                f"and has no default. Give it a default, or add it as nullable, fill it, and "
                f"then set nullable: false."))
    return out


def _fk_name(desired, fk, lk):
    cols = [c.lower() for c in _get(fk, "columns")]
    ref = _get(fk, "ref_unique_id").lower()
    for dfk in _get(desired, "foreign_keys", []):
        if [c.lower() for c in _get(dfk, "columns")] == cols \
                and "table." + lk.key(lk.nodes[_get(dfk, "ref_unique_id")]) == ref:
            return _get(dfk, "name")
    return _get(fk, "name")


def _e502(p, dialect, lk):
    if not _get(_get(dialect, "capabilities"), "index_blocks_alter"):
        return []
    mt = lk.mt
    steps = _get(p, "steps")
    desired_by_key = {lk.key(n): n for n in lk.nodes.values()}
    referencing = {}
    for cn in lk.cat_nodes.values():
        for fk in _get(cn, "foreign_keys"):
            ref = _get(fk, "ref_unique_id")
            if ref != _get(cn, "unique_id"):
                referencing.setdefault(ref, []).append((cn, fk))
    dropped = {_get(s, "relation_key").lower() for s in steps if _get(s, "kind") == "drop_table"}
    seen = set()
    out = []
    for step in steps:
        uid = _get(step, "unique_id")
        if _get(step, "kind") == "rebuild_table":
            changes = [("rebuild_table", None)]
        else:
            changes = [(_get(r, "kind"), _get(r, "column")) for r in _get(step, "reasons")]
        for kind, column in changes:
            blocks_ref = kind in _FK_BLOCKED or (
                kind == "add_column"
                and not _get(_find_column(lk.nodes[uid], column), "nullable", True))
            own = kind == "drop_column"
            if not (blocks_ref or own):
                continue
            node = lk.nodes[uid]
            cnode = lk.by_key[lk.key(node)]
            cuid = _get(cnode, "unique_id")
            rk = mt.relation_key(node)
            path = _get(node, "original_file_path")
            if blocks_ref:
                for rn, fk in referencing.get(cuid, []):
                    rn_key = mt.relation_key(rn).lower()
                    if rn_key in dropped:
                        continue
                    k = (cuid, _get(rn, "unique_id"), _get(fk, "name"))
                    if k in seen:
                        continue
                    seen.add(k)
                    rd = desired_by_key.get(rn_key)
                    rnode = rd if rd is not None else rn
                    ref_rk = mt.relation_key(rnode)
                    name = _fk_name(rd, fk, lk)
                    out.append(_refusal(
                        "E502", rk, column, path,
                        f"Cannot change {rk}: the foreign key {name} of {ref_rk} depends on it, "
                        f"and DuckDB can't alter or rebuild a table that a foreign key depends "
                        f"on. Set that key's enforcement to test (or remove it from the model), "
                        f"run dmt apply --select {_get(rnode, 'name')} to rebuild {ref_rk} "
                        f"without it, then plan again."))
            if own:
                for fk in _get(cnode, "foreign_keys"):
                    if _get(fk, "ref_unique_id") == cuid:
                        continue
                    k = (cuid, cuid, _get(fk, "name"))
                    if k in seen:
                        continue
                    seen.add(k)
                    name = _fk_name(node, fk, lk)
                    out.append(_refusal(
                        "E502", rk, column, path,
                        f"Cannot drop {rk}.{column}: the table's foreign key {name} depends on "
                        f"it, and DuckDB can't drop a column of a table that holds a foreign "
                        f"key. Set that key's enforcement to test (or remove it from the model) "
                        f"and plan again: {rk} is then rebuilt without the key, and the column "
                        f"dropped with it."))
    return out


def _refusals(p, manifest, catalog, conn, dialect, repo_root):
    mt = _dep("manifest_types", repo_root)
    lk = _Lookup(manifest, catalog, mt)
    return _e501(p, manifest, catalog, conn, dialect, lk, repo_root) + _e502(p, dialect, lk)


def _print_refusals(refusals):
    for r in refusals:
        path = _get(r, "path")
        line = f"error {_get(r, 'code')}: {_get(r, 'message')}"
        print(f"{path}: {line}" if path else line, file=sys.stderr)


def _write_refusal_plan(p, refusals, target_dir, repo_root):
    mt = _dep("manifest_types", repo_root)
    os.makedirs(target_dir, exist_ok=True)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    data = {
        "metadata": mt.new_metadata(),
        "project_name": _get(p, "project_name"),
        "target_name": _get(p, "target_name"),
        "adapter_type": _get(p, "adapter_type"),
        "refusals": refusals,
    }
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


# --------------------------------------------------------------------------- preflight (R-011, R-012)


def _preflight(p, manifest, catalog, dialect, conn, sample_size, repo_root):
    mt = _dep("manifest_types", repo_root)
    it = _dep("integrity_tests", repo_root)
    nodes = _get(manifest, "nodes")
    enforcement = _get(p, "enforcement")
    cat_keys = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    targets = set()
    entities = set()
    for step in _get(p, "steps"):
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        found = []
        if kind == "add_constraint":
            modes = _get(enforcement, uid)
            found = [(uid, _get(r, "constraint")) for r in _get(step, "reasons")
                     if _get(modes, _get(r, "constraint")) == "native"]
        elif kind == "alter_column_nullable":
            found = [(uid, _get(r, "column")) for r in _get(step, "reasons")
                     if _get(_get(r, "detail"), "nullable") is False]
        elif kind == "rebuild_table":
            modes = _get(enforcement, uid)
            found = [(uid, name) for name, mode in modes.items() if mode == "native"]
            found += [(uid, _get(c, "name")) for c in _get(nodes[uid], "columns")
                      if not _get(c, "nullable")]
        if found and mt.relation_key(nodes[uid]).lower() in cat_keys:
            targets.update(found)
            entities.add(uid)
    tests = it.build_tests(manifest, enforcement, dialect, select=sorted(entities),
                           include_native=True, repo_root=repo_root)
    tests = [t for t in tests if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = it.run_tests(tests, conn, dialect, sample_size=sample_size)
    results = _get(run, "results")
    violated = 0
    for r in results:
        status = _get(r, "status")
        rk = mt.relation_key(nodes[_get(r, "unique_id")])
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(r, 'failures')} existing rows violate "
                  f"{_get(r, 'constraint')} on {rk}")
            for row in _get(r, "sample"):
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {_get(r, 'constraint')} on {rk}: "
                  f"{_get(r, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


# --------------------------------------------------------------------------- debug


def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), project_dir,
                  os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    for d in candidates:
        if d and os.path.isfile(os.path.join(d, "profiles.yml")):
            return os.path.abspath(d)
    return None


def _cmd_debug(args, repo_root):
    ct = _dep("compile_task", repo_root)
    mt = _dep("manifest_types", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    print(f"dmt version: {_get(mt.new_metadata(), 'dmt_version')}")
    print(f"project: {_get(project, 'name')}")
    print(f"project directory: {project_dir}")
    print(f"profiles directory: {_profiles_dir(args, project_dir)}")
    print(f"profile: {_get(target, 'profile_name')}")
    print(f"target: {_get(target, 'target_name')}")
    print(f"  type: {_get(target, 'type')}")
    print(f"  schema: {_get(target, 'schema')}")
    print(f"  database: {_get(target, 'database')}")
    print("  credentials:")
    for key, value in _get(target, "credentials").items():
        secret = any(part in key.lower() for part in _SECRET_PARTS)
        print(f"    {key}: {'***' if secret else value}")
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    try:
        conn = cn.connect(target, repo_root=repo_root)
        try:
            conn.query(sql)
        finally:
            conn.close()
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    print("Connection test: OK")
    return 0


# --------------------------------------------------------------------------- plan


def _cmd_plan(args, repo_root):
    if args.preflight and args.offline:
        print(_PREFLIGHT_OFFLINE, file=sys.stderr)
        return 3
    ct = _dep("compile_task", repo_root)
    mt = _dep("manifest_types", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    state = _load_state(args, repo_root)
    selection = _selection(args, manifest, state, repo_root)
    if args.offline:
        return _plan_finish(args, ctx, manifest, mt.Manifest(), state, selection, None, repo_root)
    cn = _dep("connectors", repo_root)
    conn = cn.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        catalog = _introspect(conn, ctx, manifest, repo_root)
        previous = _previous(args, state, conn, ctx, repo_root)
        return _plan_finish(args, ctx, manifest, catalog, previous, selection, conn, repo_root)
    finally:
        conn.close()


def _plan_finish(args, ctx, manifest, catalog, previous, selection, conn, repo_root):
    mp = _dep("migration_planner", repo_root)
    dialect = _get(ctx, "dialect")
    target_dir = _get(ctx, "target_dir")
    try:
        p = mp.plan(manifest, catalog, dialect, previous=previous, select=selection,
                    repo_root=repo_root)
    except mp.PlanError as exc:
        _print_plan_error(exc)
        return 1
    if conn is not None:
        refusals = _refusals(p, manifest, catalog, conn, dialect, repo_root)
        if refusals:
            _print_refusals(refusals)
            _write_refusal_plan(p, refusals, target_dir, repo_root)
            return 2
    mp.write_plan(p, target_dir)
    sql = mp.render_sql(p)
    if sql:
        print(sql.rstrip("\n"))
    for warning in _get(p, "warnings"):
        print(f"Warning: {warning}")
    steps = _get(p, "steps")
    if steps:
        summary = _get(p, "summary")
        print(f"Plan: {_get(summary, 'additive')} to add, {_get(summary, 'safe')} safe, "
              f"{_get(summary, 'destructive')} destructive")
    else:
        print("No changes.")
    if args.preflight and _preflight(p, manifest, catalog, dialect, conn,
                                     args.sample_size or 5, repo_root):
        return 1
    if args.detailed_exitcode and steps:
        return 2
    return 0


# --------------------------------------------------------------------------- apply


def _group_status(statuses):
    if "error" in statuses:
        return "error"
    if "rolled_back" in statuses:
        return "rolled_back"
    if "skipped" in statuses:
        return "skipped"
    return "success"


def _extension_name(sql):
    m = re.search(r'CREATE\s+EXTENSION\s+(?:IF\s+NOT\s+EXISTS\s+)?("(?:[^"]|"")+"|[^\s;]+)',
                  sql, re.IGNORECASE)
    return m.group(1).strip('"')


def _default_hint(group):
    for step in _get(group, "steps"):
        for r in _get(step, "reasons"):
            detail = _get(r, "detail")
            if _get(r, "kind") == "alter_column_default" and _get(detail, "sql") \
                    and _get(detail, "from") is not None:
                q = json.dumps(_get(detail, "from"), ensure_ascii=False)
                return _escape_template("    write in the model: default: {sql: " + q + "}")
    return None


def _cmd_apply(args, repo_root):
    started = time.monotonic()
    ct = _dep("compile_task", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    target_dir = _get(ctx, "target_dir")
    state = _load_state(args, repo_root)
    selection = _selection(args, manifest, state, repo_root)

    def refused():
        _write_run_results(target_dir, "apply", "refused", [], started, repo_root)

    if args.plan_file:
        with open(args.plan_file, encoding="utf-8") as f:
            saved_data = json.load(f)
        if "refusals" in saved_data:
            _print_refusals(saved_data["refusals"])
            refused()
            return 2
    cn = _dep("connectors", repo_root)
    conn = cn.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        return _apply_on(args, ctx, manifest, state, selection, conn, refused, started,
                         repo_root)
    finally:
        conn.close()


def _apply_on(args, ctx, manifest, state, selection, conn, refused, started, repo_root):
    mp = _dep("migration_planner", repo_root)
    de = _dep("deploy_executor", repo_root)
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")
    catalog = _introspect(conn, ctx, manifest, repo_root)
    previous = _previous(args, state, conn, ctx, repo_root)
    try:
        fresh = mp.plan(manifest, catalog, dialect, previous=previous, select=selection,
                        repo_root=repo_root)
    except mp.PlanError as exc:
        _print_plan_error(exc)
        return 1
    refusals = _refusals(fresh, manifest, catalog, conn, dialect, repo_root)
    if refusals:
        _print_refusals(refusals)
        refused()
        return 2
    p = fresh
    if args.plan_file:
        saved = mp.read_plan(args.plan_file)
        if [_get(s, "sql") for s in _get(saved, "steps")] != \
                [_get(s, "sql") for s in _get(fresh, "steps")]:
            print("plan is stale: re-run dmt plan", file=sys.stderr)
            refused()
            return 2
        p = saved
    if args.preflight and _preflight(p, manifest, catalog, dialect, conn,
                                     args.sample_size or 5, repo_root):
        print("Apply refused: existing rows violate constraints the plan would enforce",
              file=sys.stderr)
        refused()
        return 2
    try:
        result = de.apply(p, conn, dialect, manifest=manifest, audit_schema=_audit_schema(ctx),
                          allow_destructive=args.allow_destructive,
                          hooks_start=_get(project, "on_apply_start"),
                          hooks_end=_get(project, "on_apply_end"),
                          break_lock=args.break_lock, repo_root=repo_root)
    except (de.PolicyRefused, de.LockHeld):
        refused()
        raise

    steps = _get(p, "steps")
    step_results = _get(result, "steps")
    by_index = {_get(r, "index"): r for r in step_results}
    groups = mp.group_steps(steps)
    statuses = []
    for g in groups:
        st = _group_status([_get(by_index.get(_get(s, "index")), "status")
                            for s in _get(g, "steps")])
        statuses.append(st)
        print(f"{_get(g, 'label')} {st} {_get(g, 'description')}")

    status = _get(result, "status")
    code = 0
    if status == "error":
        failed = next(r for r in step_results if _get(r, "status") == "error")
        print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
        if _get(failed, "kind") == "create_extension":
            name = _extension_name(_get(failed, "sql"))
            print(f"could not create extension {name}: the role needs the right to create it, "
                  f"or an administrator can run CREATE EXTENSION {name} first, after which "
                  f"dmt leaves it alone")
        code = 1
    elif status == "partial":
        validate = [st for g, st in zip(groups, statuses)
                    if any(_get(s, "phase") == "validate" for s in _get(g, "steps"))]
        failed_count = sum(1 for st in validate if st != "success")
        print(f"Apply partly complete: {failed_count} of {len(validate)} constraint "
              f"validation(s) failed; those constraints are in place but existing rows were "
              f"not checked")
        code = 1
    else:
        print(f"Apply complete: {len(groups)} change(s)")
        if steps and not args.skip_convergence_check:
            catalog2 = _introspect(conn, ctx, manifest, repo_root)
            again = mp.plan(manifest, catalog2, dialect, previous=manifest, select=selection,
                            repo_root=repo_root)
            again_steps = _get(again, "steps")
            if again_steps:
                groups2 = mp.group_steps(again_steps)
                print(f"Apply did not converge: a fresh plan still has {len(groups2)} "
                      f"change(s):")
                for g in groups2:
                    print(f"  {_get(g, 'label')} {_get(g, 'description')}")
                    hint = _default_hint(g)
                    if hint is not None:
                        print(hint)
                status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")

    results = [{
        "index": _get(r, "index"),
        "kind": _get(r, "kind"),
        "unique_id": _get(r, "unique_id"),
        "status": _get(r, "status"),
        "message": _get(r, "message"),
        "duration_ms": _get(r, "duration_ms"),
        "sql": _get(r, "sql"),
    } for r in step_results]
    _write_run_results(target_dir, "apply", status, results, started, repo_root)
    return code


# --------------------------------------------------------------------------- test


def _cmd_test(args, repo_root):
    started = time.monotonic()
    ct = _dep("compile_task", repo_root)
    dc = _dep("dialect_core", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    selection = _selection(args, manifest, None, repo_root)
    dialect = _get(ctx, "dialect")
    target_dir = _get(ctx, "target_dir")
    nodes = _get(manifest, "nodes")
    ids = selection if selection is not None else list(nodes)
    entity_ids = [uid for uid in ids if _get(nodes[uid], "resource_type") == "entity"]
    capabilities = _get(dialect, "capabilities")
    modes = {uid: _get(dc.resolve_enforcement(nodes[uid], capabilities, strict=False), "modes")
             for uid in entity_ids}

    if args.fixtures:
        fx = _dep("constraint_fixtures", repo_root)
        project = _get(ctx, "project")
        try:
            fixtures = fx.load_fixtures(_get(ctx, "project_dir"),
                                        _get(project, "fixture_paths"), manifest)
        except fx.FixtureError as exc:
            for message in _get(exc, "messages", []):
                print(message, file=sys.stderr)
            return 1
        if not fixtures:
            print("No fixtures found.")
            return 0
        conn = cn.connect(_get(ctx, "target"), repo_root=repo_root)
        try:
            run = fx.run_fixtures(fixtures, manifest, modes, conn, dialect, select=selection,
                                  repo_root=repo_root)
        finally:
            conn.close()
        results = _get(run, "results")
        for r in results:
            st = _get(r, "status")
            if st == "pass":
                print(f"PASS {_get(r, 'name')} ({_get(r, 'message')})")
            elif st == "fail":
                print(f"FAIL {_get(r, 'name')}: {_get(r, 'message')}")
            else:
                print(f"ERROR {_get(r, 'name')}: {_get(r, 'message')}")
        summary = _get(run, "summary")
        print(f"Fixtures: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
              f"{_get(summary, 'error')} errored")
        status = _get(run, "status")
        _write_run_results(target_dir, "test", status, [_as_dict(r) for r in results],
                           started, repo_root)
        return 1 if status == "fail" else 0

    it = _dep("integrity_tests", repo_root)
    ci = _dep("catalog_introspector", repo_root)
    target = _get(ctx, "target")
    sub = copy.copy(manifest)
    sub.nodes = {uid: nodes[uid] for uid in entity_ids}
    conn = cn.connect(target, repo_root=repo_root)
    try:
        catalog = ci.introspect(conn, dialect, ci.schemas_for(sub, extra=[]),
                                database=_get(target, "database"), repo_root=repo_root)
        aligned = dc.align_names(manifest, catalog, dialect)
        amanifest, adialect = aligned[0], aligned[1]
        tests = it.build_tests(amanifest, modes, adialect, select=selection,
                               include_native=args.all_tests, repo_root=repo_root)
        run = it.run_tests(tests, conn, adialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results")
    for r in results:
        st = _get(r, "status")
        if st == "pass":
            print(f"PASS {_get(r, 'name')}")
        elif st == "fail":
            print(f"FAIL {_get(r, 'name')} ({_get(r, 'failures')} violating rows)")
        else:
            print(f"ERROR {_get(r, 'name')}: {_get(r, 'message')}")
    summary = _get(run, "summary")
    print(f"Tests: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
          f"{_get(summary, 'error')} errored")
    status = _get(run, "status")
    _write_run_results(target_dir, "test", status, [_as_dict(r) for r in results],
                       started, repo_root)
    return 1 if status == "fail" else 0


# --------------------------------------------------------------------------- unlock


def _cmd_unlock(args, repo_root):
    ct = _dep("compile_task", repo_root)
    cn = _dep("connectors", repo_root)
    de = _dep("deploy_executor", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    conn = cn.connect(target, repo_root=repo_root)
    try:
        n = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(project, "name"), _get(target, "target_name"),
                            repo_root=repo_root)
    finally:
        conn.close()
    print(f"Released {n} lock(s)")
    return 0


_COMMANDS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


# --------------------------------------------------------------------------- main


def _main(argv, repo_root):
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    ct = _dep("compile_task", repo_root)
    parser = _build_parser(verb, ct)
    try:
        args = parser.parse_args(argv[1:])
    except _ParserExit as exc:
        return exc.status
    except _ParserError as exc:
        parser.print_usage(sys.stderr)
        print(f"{parser.prog}: error: {exc}", file=sys.stderr)
        return 3
    return _COMMANDS[verb](args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except Exception as exc:
        names = {k.__name__ for k in type(exc).__mro__}
        code = next((c for n, c in _EXIT_CODES.items() if n in names), 1)
        print(f"error: {exc}", file=sys.stderr)
        return code
