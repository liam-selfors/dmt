"""Interop task: the dmt ``import`` and ``dbt`` verbs."""

import argparse
import importlib.util
import os
import sys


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
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root() or "", "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _build_parser(compile_task, adapter_types):
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="command", required=True)

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True)
    wh.add_argument("--out", required=True)
    wh.add_argument("--overwrite", action="store_true")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None)
    wh.add_argument("--no-constraint-names", action="store_true")

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, choices=list(adapter_types))
    ddl.add_argument("--out", required=True)
    ddl.add_argument("--default-schema", default="public")
    ddl.add_argument("--overwrite", action="store_true")
    ddl.add_argument("files", nargs="+", metavar="FILE")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="command", required=True)

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True)
    exp.add_argument("--contracts", action="store_true")
    exp.add_argument("--no-dbt-utils", action="store_true")
    exp.add_argument("--overwrite", action="store_true")

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True)

    return parser


def _fold_default(adapter_type):
    if adapter_type in ("snowflake", "oracle"):
        return "lower"
    return "preserve"


def _relation_key(node):
    parts = []
    database = _get(node, "database")
    if database is not None:
        parts.append(str(database))
    parts.append(str(_get(node, "schema")))
    parts.append(str(_get(node, "name")))
    return ".".join(parts).lower()


def _with_nodes(catalog, nodes):
    if isinstance(catalog, dict):
        result = dict(catalog)
        result["nodes"] = nodes
        return result
    import copy

    result = copy.copy(catalog)
    setattr(result, "nodes", nodes)
    return result


def _write_and_report(reverse_engineer, catalog, out_dir, fold_case,
                      keep_constraint_names, overwrite):
    files = reverse_engineer.to_model_files(
        catalog, fold_case=fold_case, keep_constraint_names=keep_constraint_names
    )
    written = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path, file=sys.stdout)
    print("Imported %d table(s)" % len(files), file=sys.stdout)
    return 0


def _import_warehouse(args, compile_task, repo_root):
    connectors = _load("connectors", repo_root)
    introspector = _load("catalog-introspector", repo_root)
    reverse_engineer = _load("reverse-engineer", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = introspector.introspect(
            conn, dialect, list(args.schema), repo_root=repo_root
        )
    fold_case = args.fold_case or _fold_default(_get(target, "type"))
    if args.no_constraint_names:
        keep = False
    else:
        keep = _get(_get(dialect, "capabilities"), "constraint_names")
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _write_and_report(
        reverse_engineer, catalog, out_dir, fold_case, keep, args.overwrite
    )


def _import_ddl(args, compile_task, dialect_registry, repo_root):
    ddl_importer = _load("ddl-importer", repo_root)
    reverse_engineer = _load("reverse-engineer", repo_root)
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    warnings = []
    merged = {}
    first_catalog = None
    for path in args.files:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(
            text, args.dialect, default_schema=args.default_schema,
            repo_root=repo_root,
        )
        catalog = _get(result, "catalog")
        if first_catalog is None:
            first_catalog = catalog
        warnings.extend(_get(result, "warnings") or [])
        for uid, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in merged:
                warnings.append(
                    "table %s is defined again in %s; the later definition "
                    "replaces the earlier one" % (key, path)
                )
            merged[key] = (uid, node)
    for text in warnings:
        print("warning: %s" % text, file=sys.stderr)
    nodes = {uid: node for uid, node in merged.values()}
    catalog = _with_nodes(first_catalog, nodes)
    dialect = dialect_registry.get_dialect(args.dialect, repo_root=repo_root)
    keep = _get(_get(dialect, "capabilities"), "constraint_names")
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _write_and_report(
        reverse_engineer, catalog, out_dir, _fold_default(args.dialect), keep,
        args.overwrite,
    )


def _compile(args, compile_task, repo_root):
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


def _dbt_export(args, compile_task, repo_root):
    dbt_exporter = _load("dbt-exporter", repo_root)
    ctx, manifest = _compile(args, compile_task, repo_root)
    if manifest is None:
        return 1
    files = dbt_exporter.export(
        manifest, _get(ctx, "dialect"), contracts=args.contracts,
        dbt_utils=not args.no_dbt_utils, repo_root=repo_root,
    )
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    paths = [(os.path.join(out_dir, rel), files[rel]) for rel in sorted(files)]
    if not args.overwrite:
        for path, _ in paths:
            if os.path.exists(path):
                print("error: %s exists; pass --overwrite to replace it" % path,
                      file=sys.stderr)
                return 1
    for path, text in paths:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(path, file=sys.stdout)
    return 0


def _dbt_lineage(args, compile_task, repo_root):
    dbt_importer = _load("dbt-importer", repo_root)
    ctx, manifest = _compile(args, compile_task, repo_root)
    if manifest is None:
        return 1
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    nodes = _get(manifest, "nodes") or {}
    entities = [(uid, nodes[uid]) for uid in sorted(nodes) if uid.startswith("entity.")]
    keys = sorted({_relation_key(node) for _, node in entities})
    links = dbt_importer.link(lineage, keys)
    for uid, node in entities:
        entry = _get(links, _relation_key(node))
        if entry is None:
            continue
        sources = _get(entry, "sources") or []
        models = _get(entry, "models") or []
        if not sources and not models:
            continue
        print("%s: %d source(s), %d model(s)"
              % (_get(node, "name"), len(sources), len(models)), file=sys.stdout)
        for model_id in models:
            print("  %s" % model_id, file=sys.stdout)
    return 0


def main(argv, *, repo_root=None):
    compile_task = _load("compile-task", repo_root)
    dialect_registry = _load("dialect-registry", repo_root)
    parser = _build_parser(compile_task, dialect_registry.adapter_types())
    try:
        args = parser.parse_args(list(argv))
    except SystemExit:
        return 3
    connectors = _load("connectors", repo_root)
    try:
        if args.verb == "import":
            if args.command == "warehouse":
                return _import_warehouse(args, compile_task, repo_root)
            return _import_ddl(args, compile_task, dialect_registry, repo_root)
        if args.command == "export":
            return _dbt_export(args, compile_task, repo_root)
        return _dbt_lineage(args, compile_task, repo_root)
    except connectors.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
