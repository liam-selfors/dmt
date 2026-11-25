"""Interop task: the dmt ``import`` and ``dbt`` verbs."""

import argparse
import importlib.util
import os
import sys


_DEPS = {
    "compile_task": "compile-task",
    "connectors": "connectors",
    "catalog_introspector": "catalog-introspector",
    "reverse_engineer": "reverse-engineer",
    "ddl_importer": "ddl-importer",
    "dbt_exporter": "dbt-exporter",
    "dbt_importer": "dbt-importer",
    "dialect_registry": "dialect-registry",
}

_LOWER_FOLD = ("snowflake", "oracle")

_TOP_USAGE = (
    "usage: dmt import warehouse [common] --schema S [--schema S ...] --out DIR "
    "[--overwrite] [--fold-case lower|preserve] [--no-constraint-names]\n"
    "       dmt import ddl [common] --dialect TYPE --out DIR [--default-schema S] "
    "[--overwrite] FILE [FILE ...]\n"
    "       dmt dbt export [common] --out DIR [--contracts] [--no-dbt-utils] [--overwrite]\n"
    "       dmt dbt lineage [common] --dbt-manifest FILE\n"
)


# ---------------------------------------------------------------- loading

def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load(name, repo_root):
    slug = _DEPS[name]
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root() or "", "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.join(base, name)]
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


# ---------------------------------------------------------------- parsing

class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)


def _build_parser(verb, sub, compile_task, repo_root):
    parser = _Parser(prog="dmt %s %s" % (verb, sub), allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    if verb == "import" and sub == "warehouse":
        parser.add_argument("--schema", action="append", required=True)
        parser.add_argument("--out", required=True)
        parser.add_argument("--overwrite", action="store_true")
        parser.add_argument("--fold-case", choices=["lower", "preserve"], default=None)
        parser.add_argument("--no-constraint-names", action="store_true")
    elif verb == "import" and sub == "ddl":
        registry = _load("dialect_registry", repo_root)
        parser.add_argument("--dialect", required=True,
                            choices=list(registry.adapter_types()))
        parser.add_argument("--out", required=True)
        parser.add_argument("--default-schema", default="public")
        parser.add_argument("--overwrite", action="store_true")
        parser.add_argument("files", nargs="+", metavar="FILE")
    elif verb == "dbt" and sub == "export":
        parser.add_argument("--out", required=True)
        parser.add_argument("--contracts", action="store_true")
        parser.add_argument("--no-dbt-utils", action="store_true")
        parser.add_argument("--overwrite", action="store_true")
    else:
        parser.add_argument("--dbt-manifest", required=True)
    return parser


_SUBCOMMANDS = {
    "import": ("warehouse", "ddl"),
    "dbt": ("export", "lineage"),
}


# ---------------------------------------------------------------- helpers

def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(str(p) for p in parts if p).lower()


def _constraint_names(dialect):
    caps = _get(dialect, "capabilities")
    return bool(_get(caps, "constraint_names"))


def _convert_and_write(catalog, fold_case, keep_names, out_dir, overwrite, repo_root):
    reverse_engineer = _load("reverse_engineer", repo_root)
    try:
        files = reverse_engineer.to_model_files(
            catalog, fold_case=fold_case, keep_constraint_names=keep_names)
        paths = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    except reverse_engineer.ReverseEngineerError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 1
    for path in paths:
        sys.stdout.write("%s\n" % path)
    sys.stdout.write("Imported %d table(s)\n" % len(paths))
    return 0


def _context(compile_task, args, needs_target, repo_root):
    try:
        return compile_task.build_context(args, needs_target=needs_target,
                                          repo_root=repo_root)
    except Exception as exc:
        sys.stderr.write("error: %s\n" % exc)
        return None


def _compile(compile_task, ctx, repo_root):
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return None
    return _get(outcome, "manifest")


# ---------------------------------------------------------------- verbs

def _import_warehouse(args, compile_task, repo_root):
    ctx = _context(compile_task, args, True, repo_root)
    if ctx is None:
        return 3
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    connectors = _load("connectors", repo_root)
    introspector = _load("catalog_introspector", repo_root)
    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 4
    with conn:
        catalog = introspector.introspect(
            conn, dialect, list(args.schema),
            database=_get(target, "database"), repo_root=repo_root)
    fold_case = args.fold_case
    if fold_case is None:
        fold_case = "lower" if _get(target, "type") in _LOWER_FOLD else "preserve"
    keep_names = False if args.no_constraint_names else _constraint_names(dialect)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(catalog, fold_case, keep_names, out_dir,
                              args.overwrite, repo_root)


def _import_ddl(args, compile_task, repo_root):
    ctx = _context(compile_task, args, False, repo_root)
    if ctx is None:
        return 3
    ddl_importer = _load("ddl_importer", repo_root)
    registry = _load("dialect_registry", repo_root)
    merged = None
    by_key = {}
    nodes = {}
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(text, args.dialect,
                                         default_schema=args.default_schema,
                                         repo_root=repo_root)
        catalog = _get(result, "catalog")
        warnings = list(_get(result, "warnings") or [])
        if merged is None:
            merged = catalog
        for uid, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in by_key:
                warnings.append(
                    "table %s is defined again in %s; the later definition "
                    "replaces the earlier one" % (key, path))
                del nodes[by_key[key]]
            by_key[key] = uid
            nodes[uid] = node
        for warning in warnings:
            sys.stderr.write("warning: %s\n" % warning)
    if isinstance(merged, dict):
        merged = dict(merged)
        merged["nodes"] = nodes
    else:
        import copy
        merged = copy.copy(merged)
        setattr(merged, "nodes", nodes)
    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _LOWER_FOLD else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(merged, fold_case, _constraint_names(dialect),
                              out_dir, args.overwrite, repo_root)


def _dbt_export(args, compile_task, repo_root):
    ctx = _context(compile_task, args, True, repo_root)
    if ctx is None:
        return 3
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    exporter = _load("dbt_exporter", repo_root)
    files = exporter.export(manifest, _get(ctx, "dialect"),
                            contracts=args.contracts,
                            dbt_utils=not args.no_dbt_utils,
                            repo_root=repo_root)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    targets = [(os.path.join(out_dir, rel), files[rel]) for rel in sorted(files)]
    if not args.overwrite:
        existing = [p for p, _ in targets if os.path.exists(p)]
        if existing:
            for p in existing:
                sys.stderr.write("error: %s already exists; use --overwrite\n" % p)
            return 1
    for path, text in targets:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        sys.stdout.write("%s\n" % path)
    return 0


def _dbt_lineage(args, compile_task, repo_root):
    ctx = _context(compile_task, args, True, repo_root)
    if ctx is None:
        return 3
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    dbt_importer = _load("dbt_importer", repo_root)
    try:
        lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    except dbt_importer.DbtImportError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 1
    entities = []
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if uid.startswith("entity."):
            entities.append((uid, node, _relation_key(node)))
    keys = sorted(set(key for _, _, key in entities))
    links = dbt_importer.link(lineage, keys)
    for uid, node, key in sorted(entities, key=lambda e: e[0]):
        entry = links.get(key) or {}
        sources = list(_get(entry, "sources") or [])
        models = list(_get(entry, "models") or [])
        if not sources and not models:
            continue
        sys.stdout.write("%s: %d source(s), %d model(s)\n"
                         % (_get(node, "name"), len(sources), len(models)))
        for model_id in models:
            sys.stdout.write("  %s\n" % model_id)
    return 0


_HANDLERS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


def main(argv, *, repo_root=None):
    argv = list(argv)
    if len(argv) < 2 or argv[0] not in _SUBCOMMANDS or argv[1] not in _SUBCOMMANDS[argv[0]]:
        sys.stderr.write(_TOP_USAGE)
        return 3
    verb, sub = argv[0], argv[1]
    compile_task = _load("compile_task", repo_root)
    parser = _build_parser(verb, sub, compile_task, repo_root)
    try:
        args = parser.parse_args(argv[2:])
    except _UsageError:
        return 3
    return _HANDLERS[(verb, sub)](args, compile_task, repo_root)
