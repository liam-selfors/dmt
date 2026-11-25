"""dmt import and dbt verbs: import warehouse/ddl, dbt export/lineage."""
import argparse
import copy
import importlib.util
import os
import sys

_FOLD_LOWER = ("snowflake", "oracle")


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)


def _build_parser(compile_task, adapter_types):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True)
    wh.add_argument("--out", required=True)
    wh.add_argument("--overwrite", action="store_true")
    wh.add_argument("--fold-case", choices=["lower", "preserve"])
    wh.add_argument("--no-constraint-names", action="store_true")
    wh.set_defaults(func=_import_warehouse)

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, choices=list(adapter_types))
    ddl.add_argument("--out", required=True)
    ddl.add_argument("--default-schema", default="public")
    ddl.add_argument("--overwrite", action="store_true")
    ddl.add_argument("files", nargs="+", metavar="FILE")
    ddl.set_defaults(func=_import_ddl)

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True)
    exp.add_argument("--contracts", action="store_true")
    exp.add_argument("--no-dbt-utils", action="store_true")
    exp.add_argument("--overwrite", action="store_true")
    exp.set_defaults(func=_dbt_export)

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True)
    lin.set_defaults(func=_dbt_lineage)

    return parser


def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(str(p) for p in parts if p is not None).lower()


def _with_nodes(catalog, nodes):
    if isinstance(catalog, dict):
        merged = dict(catalog)
        merged["nodes"] = nodes
        return merged
    merged = copy.copy(catalog)
    merged.nodes = nodes
    return merged


def _write_models(catalog, dialect, fold_case, keep_names, ctx, out, overwrite,
                  repo_root):
    reverse = _load("reverse-engineer", "reverse_engineer", repo_root)
    files = reverse.to_model_files(
        catalog, fold_case=fold_case, keep_constraint_names=keep_names)
    out_dir = os.path.join(_get(ctx, "project_dir"), out)
    written = reverse.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path)
    print("Imported %d table(s)" % len(written))
    return 0


def _constraint_names(dialect):
    return _get(_get(dialect, "capabilities"), "constraint_names")


def _import_warehouse(args, compile_task, repo_root):
    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector",
                         repo_root)
    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = introspector.introspect(conn, dialect, list(args.schema),
                                          repo_root=repo_root)
    fold_case = args.fold_case
    if fold_case is None:
        fold_case = ("lower" if _get(target, "type") in _FOLD_LOWER
                     else "preserve")
    keep_names = False if args.no_constraint_names else _constraint_names(dialect)
    return _write_models(catalog, dialect, fold_case, keep_names, ctx, args.out,
                         args.overwrite, repo_root)


def _import_ddl(args, compile_task, repo_root):
    ctx = compile_task.build_context(args, needs_target=False,
                                     repo_root=repo_root)
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    catalogs = []
    nodes = {}
    by_key = {}
    warnings = []
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(
            text, args.dialect, default_schema=args.default_schema,
            repo_root=repo_root)
        catalog = _get(result, "catalog")
        catalogs.append(catalog)
        warnings.extend(_get(result, "warnings"))
        for uid, node in _get(catalog, "nodes").items():
            key = _relation_key(node)
            if key in by_key:
                warnings.append(
                    "table %s is defined again in %s; the later definition "
                    "replaces the earlier one" % (key, path))
                del nodes[by_key[key]]
            by_key[key] = uid
            nodes[uid] = node
    for text in warnings:
        print("warning: %s" % text, file=sys.stderr)
    merged = _with_nodes(catalogs[0], nodes)
    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _FOLD_LOWER else "preserve"
    return _write_models(merged, dialect, fold_case, _constraint_names(dialect),
                         ctx, args.out, args.overwrite, repo_root)


def _compile(args, compile_task, repo_root):
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    return ctx, outcome


def _dbt_export(args, compile_task, repo_root):
    ctx, outcome = _compile(args, compile_task, repo_root)
    if not _get(outcome, "ok"):
        return 1
    exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    files = exporter.export(
        _get(outcome, "manifest"), _get(ctx, "dialect"),
        contracts=args.contracts, dbt_utils=not args.no_dbt_utils,
        repo_root=repo_root)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    paths = [(rel, os.path.join(out_dir, rel)) for rel in sorted(files)]
    if not args.overwrite:
        existing = [full for _, full in paths if os.path.exists(full)]
        if existing:
            for full in existing:
                print("error: %s already exists (use --overwrite)" % full,
                      file=sys.stderr)
            return 1
    for rel, full in paths:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(files[rel])
        print(full)
    return 0


def _dbt_lineage(args, compile_task, repo_root):
    ctx, outcome = _compile(args, compile_task, repo_root)
    if not _get(outcome, "ok"):
        return 1
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    manifest_nodes = _get(_get(outcome, "manifest"), "nodes")
    entities = [(uid, manifest_nodes[uid]) for uid in sorted(manifest_nodes)
                if uid.startswith("entity.")]
    keys = [_relation_key(node) for _, node in entities]
    links = dbt_importer.link(lineage, sorted(set(keys)))
    for (uid, node), key in zip(entities, keys):
        entry = _get(links, key)
        sources = _get(entry, "sources")
        models = _get(entry, "models")
        if not sources and not models:
            continue
        print("%s: %d source(s), %d model(s)"
              % (_get(node, "name"), len(sources), len(models)))
        for model_id in models:
            print("  %s" % model_id)
    return 0


def main(argv, *, repo_root=None):
    compile_task = _load("compile-task", "compile_task", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    parser = _build_parser(compile_task, registry.adapter_types())
    try:
        args = parser.parse_args(list(argv))
    except _UsageError:
        return 3
    connectors = _load("connectors", "connectors", repo_root)
    reverse = _load("reverse-engineer", "reverse_engineer", repo_root)
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    try:
        return args.func(args, compile_task, repo_root)
    except connectors.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4
    except (reverse.ReverseEngineerError, dbt_importer.DbtImportError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
