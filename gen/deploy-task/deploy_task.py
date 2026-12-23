"""dmt verbs that touch a warehouse: debug, plan, apply, test, unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

_VERBS = ("debug", "plan", "apply", "test", "unlock")

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json",
                 "private_key", "dsn")

_BLOCKED_BY_REFERENCE = ("rebuild_table", "rename_table", "rename_column",
                         "drop_column", "alter_column_type",
                         "alter_column_nullable")


# --------------------------------------------------------------------------
# helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    return dict(obj)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _dep(repo_root, slug, name):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    package = False
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        package = True
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if package else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _class_names(exc):
    return {cls.__name__ for cls in type(exc).__mro__}


def _exit_code(exc):
    names = _class_names(exc)
    if names & {"ConfigError", "SelectorError"}:
        return 3
    if "ConnectionFailed" in names:
        return 4
    if names & {"PolicyRefused", "LockHeld"}:
        return 2
    return 1


# --------------------------------------------------------------------------
# argument parsing


class _UsageError(Exception):
    pass


class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", metavar="S", nargs="+",
                       action="extend", default=None,
                       help="Include the entities these selectors match (repeatable)")
        p.add_argument("--exclude", dest="exclude", metavar="S", nargs="+",
                       action="extend", default=None,
                       help="Leave out the entities these selectors match (repeatable)")
    if verb in ("plan", "apply"):
        p.add_argument("--state", dest="state", metavar="DIR", default=None,
                       help="Read the previous manifest from DIR/manifest.json instead of the audit table")
    if verb == "plan":
        p.add_argument("--offline", dest="offline", action="store_true",
                       help="Plan against an empty catalog without connecting")
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode",
                       action="store_true",
                       help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)")
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", dest="preflight", action="store_true",
                       help="Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do")
    if verb == "apply":
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check",
                       action="store_true",
                       help="Do not re-plan after a successful apply to confirm nothing is left to change")
        p.add_argument("--allow-destructive", dest="allow_destructive",
                       action="store_true",
                       help="Allow steps that drop or rebuild objects or narrow types")
        p.add_argument("--plan", dest="plan", metavar="FILE", default=None,
                       help="Apply this saved plan.json, refused when it is stale")
        p.add_argument("--break-lock", dest="break_lock", action="store_true",
                       help="Release a stale deploy lock before applying")
    if verb == "test":
        p.add_argument("--all", dest="all", action="store_true",
                       help="Also test constraints the target enforces natively, and NOT NULL columns")
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", dest="sample_size", metavar="N",
                       type=_positive_int, default=None,
                       help="Violating rows to report per failing test (default: 5)")
    if verb == "test":
        p.add_argument("--fixtures", dest="fixtures", action="store_true",
                       help="Run the project's constraint fixtures instead of the integrity tests")
    return p


# --------------------------------------------------------------------------
# public API


def run_results(command, status, results, elapsed_seconds):
    mt = _dep(None, "manifest-types", "manifest_types")
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": list(results),
    }


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except Exception as exc:  # noqa: BLE001 - no exception escapes main
        print("error: %s" % (exc,), file=sys.stderr)
        return _exit_code(exc)


def _main(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    ct = _dep(repo_root, "compile-task", "compile_task")
    parser = _build_parser(verb, ct)
    try:
        args = parser.parse_args(argv[1:])
    except _Exit as exc:
        return exc.status
    except _UsageError as exc:
        parser.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (parser.prog, exc))
        return 3
    if getattr(args, "preflight", False) and getattr(args, "offline", False):
        print("--preflight needs a connection; it cannot be combined with --offline",
              file=sys.stderr)
        return 3
    env = _Env(args, repo_root, ct)
    return {
        "debug": _verb_debug,
        "plan": _verb_plan,
        "apply": _verb_apply,
        "test": _verb_test,
        "unlock": _verb_unlock,
    }[verb](env)


# --------------------------------------------------------------------------
# environment


class _Env:
    def __init__(self, args, repo_root, ct):
        self.args = args
        self.repo_root = repo_root
        self.ct = ct
        self.ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
        self.project = _get(self.ctx, "project")
        self.target = _get(self.ctx, "target")
        self.dialect = _get(self.ctx, "dialect")
        self.project_dir = _get(self.ctx, "project_dir")
        self.target_dir = _get(self.ctx, "target_dir")

    def mod(self, slug, name):
        return _dep(self.repo_root, slug, name)

    @property
    def mt(self):
        return self.mod("manifest-types", "manifest_types")

    @property
    def mp(self):
        return self.mod("migration-planner", "migration_planner")

    @property
    def de(self):
        return self.mod("deploy-executor", "deploy_executor")

    def project_name(self):
        return _get(self.project, "name")

    def target_name(self):
        return _get(self.target, "target_name")

    def audit_schema(self):
        defaults = _get(self.project, "defaults") or {}
        return _get(defaults, "audit_schema") or _get(self.target, "schema")

    def compile(self):
        outcome = self.ct.compile_context(self.ctx, repo_root=self.repo_root)
        if not _get(outcome, "ok"):
            self.ct.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
            return None
        return _get(outcome, "manifest")

    def load_state(self):
        sc = self.mod("state-compare", "state_compare")
        return sc.load_state(self.args.state, repo_root=self.repo_root)

    def selection(self, manifest):
        select = getattr(self.args, "select", None)
        exclude = getattr(self.args, "exclude", None)
        if not select and not exclude:
            return None
        previous = self.load_state() if getattr(self.args, "state", None) else None
        se = self.mod("selector-engine", "selector_engine")
        return se.select(manifest, select, exclude, previous=previous,
                         repo_root=self.repo_root)

    def connect(self):
        cn = self.mod("connectors", "connectors")
        return cn.connect(self.target, repo_root=self.repo_root)

    def modes(self, manifest, sel):
        dc = self.mod("dialect-core", "dialect_core")
        caps = _get(self.dialect, "capabilities")
        modes = {}
        for uid, node in (_get(manifest, "nodes") or {}).items():
            if _get(node, "resource_type") != "entity":
                continue
            if sel is not None and uid not in sel:
                continue
            resolved = dc.resolve_enforcement(node, caps, strict=False)
            modes[uid] = dict(_get(resolved, "modes") or {})
        return modes

    def catalog(self, manifest, conn):
        if conn is None:
            return self.mt.Manifest(metadata=self.mt.new_metadata())
        ci = self.mod("catalog-introspector", "catalog_introspector")
        schemas = ci.schemas_for(manifest, extra=[])
        return ci.introspect(conn, self.dialect, schemas,
                             database=_get(self.target, "database"),
                             repo_root=self.repo_root)

    def make_plan(self, manifest, sel, conn, previous=None, use_previous=False):
        catalog = self.catalog(manifest, conn)
        if not use_previous:
            if getattr(self.args, "state", None):
                previous = self.load_state()
            elif conn is not None:
                previous = self.de.read_previous(
                    conn, self.dialect, self.audit_schema(), self.project_name(),
                    self.target_name(), repo_root=self.repo_root)
        p = self.mp.plan(manifest, catalog, self.dialect, previous=previous,
                         select=sel, repo_root=self.repo_root)
        return p, catalog

    def write_run_results(self, command, status, results, elapsed):
        doc = run_results(command, status, results, elapsed)
        os.makedirs(self.target_dir, exist_ok=True)
        path = os.path.join(self.target_dir, "run_results.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, default=str)
            fh.write("\n")


# --------------------------------------------------------------------------
# debug


def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    env_dir = os.environ.get("DMT_PROFILES_DIR")
    if env_dir:
        return os.path.abspath(env_dir)
    for candidate in (project_dir, os.path.expanduser("~/.dmt"),
                      os.path.expanduser("~/.dbt")):
        if os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return candidate
    return project_dir


def _is_secret(key):
    lowered = str(key).lower()
    return any(part in lowered for part in _SECRET_PARTS)


def _verb_debug(env):
    mt = env.mt
    target = env.target
    print("dmt version: %s" % mt.dmt_version())
    print("project: %s" % env.project_name())
    print("project directory: %s" % env.project_dir)
    print("profiles directory: %s" % _profiles_dir(env.args, env.project_dir))
    print("profile: %s" % _get(target, "profile_name"))
    print("target: %s" % _get(target, "target_name"))
    print("  type: %s" % _get(target, "type"))
    print("  schema: %s" % _get(target, "schema"))
    print("  database: %s" % _get(target, "database"))
    print("  credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        print("    %s: %s" % (key, "***" if _is_secret(key) else value))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = env.connect()
        conn.query(sql)
    except Exception as exc:  # noqa: BLE001
        print("Connection test: FAILED %s" % (exc,))
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


# --------------------------------------------------------------------------
# refusals (R-DTASK-015, R-DTASK-016)


def _keys(mt, node):
    key = mt.relation_key(node).lower()
    keys = [key]
    old = _get(node, "renamed_from")
    if old:
        keys.append(key.rsplit(".", 1)[0] + "." + str(old).lower())
    return keys


def _catalog_node(mt, cat_index, node):
    for key in _keys(mt, node):
        if key in cat_index:
            return cat_index[key]
    return None


def _find_column(node, name):
    for col in _get(node, "columns") or []:
        if str(_get(col, "name")).lower() == str(name).lower():
            return col
    return None


def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column,
            "path": path, "message": message}


def _e501(env, p, manifest, catalog, conn, cat_index):
    mt = env.mt
    dialect = env.dialect
    nodes = _get(manifest, "nodes") or {}
    has_rows = {}
    seen = set()
    out = []
    for step in _get(p, "steps") or []:
        for reason in _get(step, "reasons") or []:
            if _get(reason, "kind") != "add_column":
                continue
            if not _get(_get(reason, "detail") or {}, "requires_empty_table"):
                continue
            uid = _get(step, "unique_id")
            desired = nodes.get(uid)
            column = _get(reason, "column")
            col = _find_column(desired, column)
            if col is not None and _get(col, "identity"):
                continue
            key = (uid, str(column).lower())
            if key in seen:
                continue
            seen.add(key)
            cnode = _catalog_node(mt, cat_index, desired)
            if cnode is None:
                continue
            ckey = mt.relation_key(cnode).lower()
            if ckey not in has_rows:
                sql = dialect.limit_query(
                    "SELECT 1 AS dmt_row FROM %s" % dialect.relation(cnode), 1)
                has_rows[ckey] = bool(conn.query(sql))
            if not has_rows[ckey]:
                continue
            rkey = mt.relation_key(desired)
            out.append(_refusal(
                "E501", rkey, column, _get(desired, "original_file_path"),
                "Cannot add %s.%s: the table has rows, and the column is not "
                "nullable and has no default. Give it a default, or add it as "
                "nullable, fill it, and then set nullable: false." % (rkey, column)))
    return out


def _desired_fk_name(mt, nodes, desired_holder, fk, ref_key):
    if desired_holder is not None:
        cols = [str(c).lower() for c in _get(fk, "columns") or []]
        for dfk in _get(desired_holder, "foreign_keys") or []:
            if [str(c).lower() for c in _get(dfk, "columns") or []] != cols:
                continue
            rnode = nodes.get(_get(dfk, "ref_unique_id"))
            if rnode is not None and ref_key in _keys(mt, rnode):
                return _get(dfk, "name")
    return _get(fk, "name")


def _e502(env, p, manifest, catalog, cat_index):
    mt = env.mt
    nodes = _get(manifest, "nodes") or {}
    cat_nodes = list((_get(catalog, "nodes") or {}).values())
    by_key = {}
    for node in nodes.values():
        for key in _keys(mt, node):
            by_key.setdefault(key, node)
    steps = _get(p, "steps") or []
    dropped = {str(_get(s, "relation_key") or "").lower()
               for s in steps if _get(s, "kind") == "drop_table"}
    seen = set()
    out = []
    for step in steps:
        uid = _get(step, "unique_id")
        desired = nodes.get(uid) if uid is not None else None
        if desired is not None:
            cnode = _catalog_node(mt, cat_index, desired)
        else:
            cnode = cat_index.get(str(_get(step, "relation_key") or "").lower())
        if cnode is None:
            continue
        ckey = mt.relation_key(cnode)
        c_uid = str(_get(cnode, "unique_id")).lower()
        rkey = mt.relation_key(desired) if desired is not None else ckey
        path = _get(desired, "original_file_path") if desired is not None else None
        rebuild = _get(step, "kind") == "rebuild_table"
        for reason in _get(step, "reasons") or []:
            kind = "rebuild_table" if rebuild else _get(reason, "kind")
            column = None if rebuild else _get(reason, "column")
            blocked = kind in _BLOCKED_BY_REFERENCE
            if kind == "add_column":
                col = _find_column(desired, column)
                blocked = col is not None and not _get(col, "nullable")
            if blocked:
                for other in cat_nodes:
                    if other is cnode:
                        continue
                    okey = mt.relation_key(other)
                    if okey.lower() in dropped:
                        continue
                    holder = by_key.get(okey.lower())
                    for fk in _get(other, "foreign_keys") or []:
                        if str(_get(fk, "ref_unique_id") or "").lower() != c_uid:
                            continue
                        mark = (ckey.lower(), str(_get(other, "unique_id")),
                                _get(fk, "name"))
                        if mark in seen:
                            continue
                        seen.add(mark)
                        fk_name = _desired_fk_name(mt, nodes, holder, fk, ckey.lower())
                        ref_rk = mt.relation_key(holder) if holder is not None else okey
                        ref_name = _get(holder if holder is not None else other, "name")
                        out.append(_refusal(
                            "E502", rkey, column, path,
                            "Cannot change %s: the foreign key %s of %s depends on "
                            "it, and DuckDB can't alter or rebuild a table that a "
                            "foreign key depends on. Set that key's enforcement to "
                            "test (or remove it from the model), run dmt apply "
                            "--select %s to rebuild %s without it, then plan again."
                            % (rkey, fk_name, ref_rk, ref_name, ref_rk)))
            if kind == "drop_column":
                holder = by_key.get(ckey.lower())
                for fk in _get(cnode, "foreign_keys") or []:
                    ref_uid = str(_get(fk, "ref_unique_id") or "").lower()
                    if ref_uid == c_uid:
                        continue
                    mark = (ckey.lower(), str(_get(cnode, "unique_id")),
                            _get(fk, "name"))
                    if mark in seen:
                        continue
                    seen.add(mark)
                    ref_key = ref_uid[len("table."):] if ref_uid.startswith("table.") else ref_uid
                    fk_name = _desired_fk_name(mt, nodes, holder, fk, ref_key)
                    out.append(_refusal(
                        "E502", rkey, column, path,
                        "Cannot drop %s.%s: the table's foreign key %s depends on "
                        "it, and DuckDB can't drop a column of a table that holds a "
                        "foreign key. Set that key's enforcement to test (or remove "
                        "it from the model) and plan again: %s is then rebuilt "
                        "without the key, and the column dropped with it."
                        % (rkey, column, fk_name, rkey)))
    return out


def _refusals(env, p, manifest, catalog, conn):
    mt = env.mt
    cat_index = {}
    for node in (_get(catalog, "nodes") or {}).values():
        cat_index.setdefault(mt.relation_key(node).lower(), node)
    out = _e501(env, p, manifest, catalog, conn, cat_index)
    if _get(_get(env.dialect, "capabilities"), "index_blocks_alter"):
        out.extend(_e502(env, p, manifest, catalog, cat_index))
    return out


def _print_refusals(refusals):
    for r in refusals:
        path = _get(r, "path")
        line = "error %s: %s" % (_get(r, "code"), _get(r, "message"))
        if path:
            line = "%s: %s" % (path, line)
        print(line, file=sys.stderr)


# --------------------------------------------------------------------------
# preflight (R-DTASK-011, R-DTASK-012)


def _preflight(env, p, manifest, catalog, conn):
    mt = env.mt
    it = env.mod("integrity-tests", "integrity_tests")
    nodes = _get(manifest, "nodes") or {}
    enforcement = _get(p, "enforcement") or {}
    catalog_keys = {mt.relation_key(n).lower()
                    for n in (_get(catalog, "nodes") or {}).values()}
    targets = set()
    for step in _get(p, "steps") or []:
        uid = _get(step, "unique_id")
        node = nodes.get(uid)
        if node is None or mt.relation_key(node).lower() not in catalog_keys:
            continue
        kind = _get(step, "kind")
        modes = enforcement.get(uid) or {}
        if kind == "add_constraint":
            for reason in _get(step, "reasons") or []:
                name = _get(reason, "constraint")
                if modes.get(name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons") or []:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for col in _get(node, "columns") or []:
                if not _get(col, "nullable"):
                    targets.add((uid, _get(col, "name")))
    entities = sorted({uid for uid, _ in targets})
    tests = it.build_tests(manifest, enforcement, env.dialect, select=entities,
                           include_native=True, repo_root=env.repo_root)
    tests = [t for t in tests
             if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = it.run_tests(tests, conn, env.dialect,
                       sample_size=env.args.sample_size or 5)
    violated = 0
    results = _get(run, "results") or []
    for res in results:
        node = nodes.get(_get(res, "unique_id"))
        rkey = mt.relation_key(node)
        status = _get(res, "status")
        if status == "fail":
            violated += 1
            print("Preflight: %s existing rows violate %s on %s"
                  % (_get(res, "failures"), _get(res, "constraint"), rkey))
            for row in _get(res, "sample") or []:
                print("  %s" % json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s"
                  % (_get(res, "constraint"), rkey, _get(res, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(results), violated))
    return violated > 0


# --------------------------------------------------------------------------
# plan


def _print_plan_error(exc):
    for message in exc.messages:
        print(message, file=sys.stderr)


def _verb_plan(env):
    args = env.args
    manifest = env.compile()
    if manifest is None:
        return 1
    sel = env.selection(manifest)
    mp = env.mp
    conn = None if args.offline else env.connect()
    try:
        try:
            p, catalog = env.make_plan(manifest, sel, conn)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        if conn is not None:
            refusals = _refusals(env, p, manifest, catalog, conn)
            if refusals:
                _print_refusals(refusals)
                os.makedirs(env.target_dir, exist_ok=True)
                sql_path = os.path.join(env.target_dir, "plan.sql")
                if os.path.exists(sql_path):
                    os.remove(sql_path)
                doc = {
                    "metadata": env.mt.new_metadata(),
                    "project_name": _get(p, "project_name"),
                    "target_name": _get(p, "target_name"),
                    "adapter_type": _get(p, "adapter_type"),
                    "refusals": refusals,
                }
                with open(os.path.join(env.target_dir, "plan.json"), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh, indent=2)
                    fh.write("\n")
                return 2
        mp.write_plan(p, env.target_dir)
        sql = mp.render_sql(p)
        if sql:
            sys.stdout.write(sql if sql.endswith("\n") else sql + "\n")
        for warning in _get(p, "warnings") or []:
            print("Warning: %s" % (warning,))
        steps = _get(p, "steps") or []
        if steps:
            summary = _get(p, "summary") or {}
            print("Plan: %s to add, %s safe, %s destructive"
                  % (_get(summary, "additive"), _get(summary, "safe"),
                     _get(summary, "destructive")))
        else:
            print("No changes.")
        if args.preflight and _preflight(env, p, manifest, catalog, conn):
            return 1
        if args.detailed_exitcode:
            return 2 if steps else 0
        return 0
    finally:
        if conn is not None:
            conn.close()


# --------------------------------------------------------------------------
# apply


def _group_status(statuses):
    if "error" in statuses:
        return "error"
    if "rolled_back" in statuses:
        return "rolled_back"
    if "skipped" in statuses:
        return "skipped"
    return "success"


def _verb_apply(env):
    start = time.monotonic()
    args = env.args
    manifest = env.compile()
    if manifest is None:
        return 1
    sel = env.selection(manifest)
    mp = env.mp
    de = env.de

    def refused():
        env.write_run_results("apply", "refused", [], time.monotonic() - start)
        return 2

    if args.plan:
        with open(args.plan, encoding="utf-8") as fh:
            saved_raw = json.load(fh)
        if "refusals" in saved_raw:
            _print_refusals(saved_raw["refusals"])
            return refused()

    conn = env.connect()
    try:
        try:
            p, catalog = env.make_plan(manifest, sel, conn)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        refusals = _refusals(env, p, manifest, catalog, conn)
        if refusals:
            _print_refusals(refusals)
            return refused()
        if args.plan:
            saved = mp.read_plan(args.plan)
            saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
            fresh_sql = [_get(s, "sql") for s in _get(p, "steps") or []]
            if saved_sql != fresh_sql:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return refused()
            p = saved
        if args.preflight and _preflight(env, p, manifest, catalog, conn):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            return refused()
        try:
            result = de.apply(
                p, conn, env.dialect, manifest=manifest,
                audit_schema=env.audit_schema(),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(env.project, "on_apply_start"),
                hooks_end=_get(env.project, "on_apply_end"),
                break_lock=args.break_lock, repo_root=env.repo_root)
        except Exception as exc:
            if _class_names(exc) & {"PolicyRefused", "LockHeld"}:
                refused()
            raise

        plan_steps = list(_get(p, "steps") or [])
        step_results = list(_get(result, "steps") or [])
        by_index = {_get(s, "index"): s for s in step_results}
        groups = mp.group_steps(plan_steps)
        validate_total = 0
        validate_failed = 0
        for group in groups:
            g_steps = _get(group, "steps") or []
            statuses = [_get(by_index.get(_get(s, "index")), "status") for s in g_steps]
            status = _group_status(statuses)
            print("%s %s %s" % (_get(group, "label"), status, _get(group, "description")))
            if _get(g_steps[0], "phase") == "validate":
                validate_total += 1
                if status != "success":
                    validate_failed += 1

        apply_status = _get(result, "status")
        results = [{
            "index": _get(s, "index"),
            "kind": _get(s, "kind"),
            "unique_id": _get(s, "unique_id"),
            "status": _get(s, "status"),
            "message": _get(s, "message"),
            "duration_ms": _get(s, "duration_ms"),
            "sql": _get(s, "sql"),
        } for s in step_results]

        if apply_status == "success":
            print("Apply complete: %d change(s)" % len(groups))
            run_status = "success"
            code = 0
        elif apply_status == "partial":
            print("Apply partly complete: %d of %d constraint validation(s) failed; "
                  "those constraints are in place but existing rows were not checked"
                  % (validate_failed, validate_total))
            run_status = "partial"
            code = 1
        else:
            failed = next((s for s in step_results if _get(s, "status") == "error"), None)
            print("Apply failed at step %s: %s"
                  % (_get(failed, "index"), _get(failed, "message")))
            run_status = "error"
            code = 1

        if (apply_status == "success" and plan_steps
                and not args.skip_convergence_check):
            fresh, _ = env.make_plan(manifest, sel, conn, previous=manifest,
                                     use_previous=True)
            fresh_groups = mp.group_steps(list(_get(fresh, "steps") or []))
            if fresh_groups:
                print("Apply did not converge: a fresh plan still has %d change(s):"
                      % len(fresh_groups))
                for group in fresh_groups:
                    print("  %s %s" % (_get(group, "label"), _get(group, "description")))
                run_status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")

        env.write_run_results("apply", run_status, results, time.monotonic() - start)
        return code
    finally:
        conn.close()


# --------------------------------------------------------------------------
# test


def _verb_test(env):
    start = time.monotonic()
    args = env.args
    manifest = env.compile()
    if manifest is None:
        return 1
    sel = env.selection(manifest)
    modes = env.modes(manifest, sel)
    if args.fixtures:
        return _run_fixtures(env, manifest, modes, sel, start)
    it = env.mod("integrity-tests", "integrity_tests")
    tests = it.build_tests(manifest, modes, env.dialect, select=sel,
                           include_native=args.all, repo_root=env.repo_root)
    conn = env.connect()
    try:
        run = it.run_tests(tests, conn, env.dialect,
                           sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for res in results:
        status = _get(res, "status")
        name = _get(res, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(res, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(res, "message")))
    summary = _get(run, "summary") or {}
    print("Tests: %s passed, %s failed, %s errored"
          % (_get(summary, "pass"), _get(summary, "fail"), _get(summary, "error")))
    status = _get(run, "status")
    env.write_run_results("test", status, [_as_dict(r) for r in results],
                          time.monotonic() - start)
    return 1 if status == "fail" else 0


def _run_fixtures(env, manifest, modes, sel, start):
    cf = env.mod("constraint-fixtures", "constraint_fixtures")
    try:
        fixtures = cf.load_fixtures(env.project_dir,
                                    _get(env.project, "fixture_paths"), manifest)
    except cf.FixtureError as exc:
        for message in exc.messages:
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = env.connect()
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, env.dialect,
                              select=sel, repo_root=env.repo_root)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for res in results:
        status = _get(res, "status")
        name = _get(res, "name")
        message = _get(res, "message")
        if status == "pass":
            print("PASS %s (%s)" % (name, message))
        elif status == "fail":
            print("FAIL %s: %s" % (name, message))
        else:
            print("ERROR %s: %s" % (name, message))
    summary = _get(run, "summary") or {}
    print("Fixtures: %s passed, %s failed, %s errored"
          % (_get(summary, "pass"), _get(summary, "fail"), _get(summary, "error")))
    status = _get(run, "status")
    env.write_run_results("test", status, [_as_dict(r) for r in results],
                          time.monotonic() - start)
    return 1 if status == "fail" else 0


# --------------------------------------------------------------------------
# unlock


def _verb_unlock(env):
    conn = env.connect()
    try:
        count = env.de.release_lock(conn, env.dialect, env.audit_schema(),
                                    env.project_name(), env.target_name(),
                                    repo_root=env.repo_root)
    finally:
        conn.close()
    print("Released %s lock(s)" % (count,))
    return 0
