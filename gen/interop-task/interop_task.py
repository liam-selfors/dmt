"""dmt import / dbt verbs: move models in and out of dmt."""

import argparse
import copy
import importlib.util
import os
import sys

_VERBS = ("import", "dbt")
_USAGE = (
    "usage: dmt import {warehouse,ddl} ...\n"
    "       dmt dbt {export,lineage} ...\n"
)
_FOLD_LOWER = ("snowflake", "oracle")


# --------------------------------------------------------------------------
# dependency loading
# --------------------------------------------------------------------------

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
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, name + ".py")
        search = None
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


# --------------------------------------------------------------------------
# argument parsing
# --------------------------------------------------------------------------

class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _Exit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


def _build_parser(verb, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    parser = _Parser(prog="dmt " + verb, allow_abbrev=False)
    subs = parser.add_subparsers(dest="sub", required=True)
    if verb == "import":
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        wh = subs.add_parser("warehouse", allow_abbrev=False)
        ct.add_common_arguments(wh)
        wh.add_argument("--schema", metavar="S", action="append", required=True,
                        help="Schema to import (repeatable)")
        wh.add_argument("--out", metavar="DIR", required=True,
                        help="Directory for the model files, relative to the project directory")
        wh.add_argument("--overwrite", action="store_true",
                        help="Replace files that already exist")
        wh.add_argument("--fold-case", choices=["lower", "preserve"],
                        help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
        wh.add_argument("--no-constraint-names", action="store_true",
                        help="Leave constraint names out of the model files")

        dd = subs.add_parser("ddl", allow_abbrev=False)
        ct.add_common_arguments(dd)
        dd.add_argument("--dialect", metavar="TYPE", required=True,
                        choices=list(registry.adapter_types()),
                        help="SQL dialect of the files, as an adapter type")
        dd.add_argument("--out", metavar="DIR", required=True,
                        help="Directory for the model files, relative to the project directory")
        dd.add_argument("--default-schema", metavar="S", default="public",
                        help="Schema for tables that name none (default: public)")
        dd.add_argument("--overwrite", action="store_true",
                        help="Replace files that already exist")
        dd.add_argument("files", metavar="FILE", nargs="+",
                        help="DDL file to import (one or more)")
    else:
        ex = subs.add_parser("export", allow_abbrev=False)
        ct.add_common_arguments(ex)
        ex.add_argument("--out", metavar="DIR", required=True,
                        help="Directory for the dbt YAML files")
        ex.add_argument("--contracts", action="store_true",
                        help="Also write model contracts with enforced column types and constraints")
        ex.add_argument("--no-dbt-utils", action="store_true",
                        help="Use only dbt's builtin tests, never dbt_utils tests")
        ex.add_argument("--overwrite", action="store_true",
                        help="Replace files that already exist")

        ln = subs.add_parser("lineage", allow_abbrev=False)
        ct.add_common_arguments(ln)
        ln.add_argument("--dbt-manifest", metavar="FILE", required=True,
                        help="The dbt manifest.json to read")
    return parser


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(p for p in parts if p is not None).lower()


def _compile(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


def _convert_and_write(catalog, fold_case, keep_names, project_dir, args, repo_root):
    re_mod = _load("reverse-engineer", "reverse_engineer", repo_root)
    files = re_mod.to_model_files(catalog, fold_case=fold_case,
                                  keep_constraint_names=keep_names)
    out_dir = os.path.join(project_dir, args.out)
    written = re_mod.write_model_files(files, out_dir, overwrite=args.overwrite)
    for path in written:
        print(path)
    print("Imported %d table(s)" % len(files))
    return 0


# --------------------------------------------------------------------------
# verbs
# --------------------------------------------------------------------------

def _import_warehouse(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    cx = _load("connectors", "connectors", repo_root)
    ci = _load("catalog-introspector", "catalog_introspector", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    try:
        conn = cx.connect(target, repo_root=repo_root)
    except cx.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4
    with conn:
        catalog = ci.introspect(conn, dialect, args.schema,
                                database=_get(target, "database"),
                                repo_root=repo_root)
    fold_case = args.fold_case or (
        "lower" if _get(target, "type") in _FOLD_LOWER else "preserve")
    keep_names = (not args.no_constraint_names) and _get(
        _get(dialect, "capabilities"), "constraint_names")
    return _convert_and_write(catalog, fold_case, keep_names,
                              _get(ctx, "project_dir"), args, repo_root)


def _import_ddl(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    di = _load("ddl-importer", "ddl_importer", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    ctx = ct.build_context(args, needs_target=False, repo_root=repo_root)
    warnings = []
    merged = {}
    key_to_uid = {}
    base = None
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        result = di.import_ddl(text, args.dialect,
                               default_schema=args.default_schema,
                               repo_root=repo_root)
        warnings.extend(_get(result, "warnings"))
        base = _get(result, "catalog")
        for uid, node in _get(base, "nodes").items():
            rk = _relation_key(node)
            if rk in key_to_uid:
                warnings.append(
                    "table %s is defined again in %s; the later definition "
                    "replaces the earlier one" % (rk, path))
                del merged[key_to_uid[rk]]
            key_to_uid[rk] = uid
            merged[uid] = node
    if isinstance(base, dict):
        catalog = dict(base, nodes=merged)
    else:
        catalog = copy.copy(base)
        catalog.nodes = merged
    for text in warnings:
        print("warning: %s" % text, file=sys.stderr)
    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _FOLD_LOWER else "preserve"
    keep_names = _get(_get(dialect, "capabilities"), "constraint_names")
    return _convert_and_write(catalog, fold_case, keep_names,
                              _get(ctx, "project_dir"), args, repo_root)


def _dbt_export(args, repo_root):
    ctx, manifest = _compile(args, repo_root)
    if manifest is None:
        return 1
    exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    files = exporter.export(manifest, _get(ctx, "dialect"),
                            contracts=args.contracts,
                            dbt_utils=not args.no_dbt_utils,
                            repo_root=repo_root)
    paths = [(rel, os.path.join(args.out, rel)) for rel in sorted(files)]
    if not args.overwrite:
        existing = [p for _, p in paths if os.path.exists(p)]
        if existing:
            for p in existing:
                print("error: %s already exists; pass --overwrite to replace it" % p,
                      file=sys.stderr)
            return 1
    for rel, p in paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(files[rel])
        print(p)
    return 0


def _dbt_lineage(args, repo_root):
    ctx, manifest = _compile(args, repo_root)
    if manifest is None:
        return 1
    dbi = _load("dbt-importer", "dbt_importer", repo_root)
    lineage = dbi.read_dbt_manifest(args.dbt_manifest)
    nodes = _get(manifest, "nodes")
    entity_ids = sorted(uid for uid in nodes if uid.startswith("entity."))
    keys = {uid: _relation_key(nodes[uid]) for uid in entity_ids}
    links = dbi.link(lineage, sorted(set(keys.values())))
    for uid in entity_ids:
        entry = _get(links, keys[uid])
        sources = _get(entry, "sources")
        models = _get(entry, "models")
        if not sources:
            continue
        print("%s: %d source(s), %d model(s)"
              % (_get(nodes[uid], "name"), len(sources), len(models)))
        for model_id in models:
            print("  %s" % model_id)
    return 0


_HANDLERS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------

def _main(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    parser = _build_parser(argv[0], repo_root)
    try:
        args = parser.parse_args(argv[1:])
    except _Exit as exc:
        return exc.status
    return _HANDLERS[(argv[0], args.sub)](args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
