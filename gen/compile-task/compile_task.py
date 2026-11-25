"""dmt compile task: parse, compile, ls, lint, deps, clean, schema, and the
shared setup (common flags, context building, compiling for a target)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import shutil
import sys
from typing import Any, List

import yaml


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, name + ".py")
        search = None
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class Context:
    project: Any = None
    target: Any = None
    dialect: Any = None
    project_dir: str = None
    target_dir: str = None


@dataclasses.dataclass
class CompileOutcome:
    manifest: Any = None
    diagnostics: List[Any] = dataclasses.field(default_factory=list)
    ok: bool = False


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError("invalid --vars: %s" % exc)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("--vars must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument("--project-dir", default=".")
    parser.add_argument("--profiles-dir", default=None)
    parser.add_argument("--target", default=None)
    parser.add_argument("--vars", type=_parse_vars, default=None)
    parser.add_argument("--log-format", choices=["text", "json"], default=None)
    parser.add_argument("--log-level", choices=["debug", "info", "warn", "error"],
                        default="info")


def _add_selection(parser):
    parser.add_argument("--select", "-s", nargs="+", action="extend", default=None)
    parser.add_argument("--exclude", nargs="+", action="extend", default=None)


def _build_parser():
    parser = argparse.ArgumentParser(prog="dmt")
    sub = parser.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("parse")
    add_common_arguments(p)

    p = sub.add_parser("compile")
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", default=None)

    p = sub.add_parser("ls")
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", default=None)
    p.add_argument("--output", choices=["name", "id", "path", "json"], default="name")

    p = sub.add_parser("lint")
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps")
    add_common_arguments(p)
    p.add_argument("--upgrade", action="store_true")

    p = sub.add_parser("clean")
    add_common_arguments(p)

    sub.add_parser("schema")
    return parser


# ---------------------------------------------------------------------------
# Shared setup
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    project_config = _load("project-config", "project_config", repo_root)
    dmt_logging = _load("dmt-logging", "dmt_logging", repo_root)

    project = project_config.load_project(
        os.path.abspath(args.project_dir), cli_vars=args.vars)
    project_dir = _get(project, "project_dir")
    target_dir = os.path.join(project_dir, _get(project, "target_path"))
    os.makedirs(target_dir, exist_ok=True)

    dmt_logging.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )

    target = None
    dialect = None
    if needs_target:
        target = project_config.load_target(
            project, profiles_dir=args.profiles_dir, target=args.target,
            repo_root=repo_root)
        dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)
        dialect = dialect_registry.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root)
        defaults = _get(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults.get(key) is None:
                defaults[key] = _get(target, "schema")

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    model_compiler = _load("model-compiler", "model_compiler", repo_root)
    dialect_core = _load("dialect-core", "dialect_core", repo_root)

    project = _get(ctx, "project")
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")

    result = model_compiler.compile_project(project, target, repo_root=repo_root)
    diagnostics = list(_get(result, "diagnostics") or [])
    manifest = _get(result, "manifest")

    if manifest is not None:
        adapter = _get(target, "type")
        strict = bool(_get(project, "defaults")["strict_constraints"])
        capabilities = _get(dialect, "capabilities")
        for uid, node in (_get(manifest, "nodes") or {}).items():
            if _get(node, "resource_type") != "entity":
                continue
            path = _get(node, "original_file_path")
            options = (_get(node, "physical") or {}).get(adapter, {})
            for message in dialect.validate_physical(options):
                diagnostics.append(model_compiler.Diagnostic(
                    severity="error", code="E301",
                    message="physical.%s: %s" % (adapter, message),
                    path=path, line=None, node=uid))
            resolved = dialect_core.resolve_enforcement(node, capabilities, strict=strict)
            for message in _get(resolved, "errors") or []:
                diagnostics.append(model_compiler.Diagnostic(
                    severity="error", code="E302", message=message,
                    path=path, line=None, node=uid))

    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") == "warning"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write("%d error(s), %d warning(s)\n" % (len(errors), len(warnings)))


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    model_schema = _load("model-schema", "model_schema", repo_root)
    try:
        docs = loader.load_all(ctx.project, repo_root=repo_root)
    except loader.LoadError as exc:
        print(str(exc))
        return 1
    failed = False
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in model_schema.validate(_get(doc, "data")):
            failed = True
            line = loader.line_of(doc, _get(issue, "pointer"))
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    manifest_types = _load("manifest-types", "manifest_types", repo_root)
    manifest = outcome.manifest
    manifest_types.write_manifest(manifest, os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list((_get(manifest, "nodes") or {}).values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    relationships = sum(len(_get(n, "foreign_keys") or []) for n in nodes)
    print("Compiled %d entities, %d sources, %d relationships"
          % (entities, sources, relationships))
    return 0


def _compiled(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stdout)
    return ctx, outcome


def _cmd_ls(args, repo_root):
    ctx, outcome = _compiled(args, repo_root)
    if not outcome.ok:
        return 1
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        state_compare = _load("state-compare", "state_compare", repo_root)
        previous = state_compare.load_state(args.state, repo_root=repo_root)
    manifest = outcome.manifest
    try:
        selected = selector_engine.select(manifest, args.select, args.exclude,
                                          previous=previous, repo_root=repo_root)
    except selector_engine.SelectorError as exc:
        sys.stderr.write("%s\n" % exc)
        return 3
    nodes = _get(manifest, "nodes") or {}
    if args.output == "json":
        items = []
        for uid in selected:
            n = nodes[uid]
            items.append({"unique_id": _get(n, "unique_id"), "name": _get(n, "name"),
                          "schema": _get(n, "schema"),
                          "resource_type": _get(n, "resource_type"),
                          "path": _get(n, "original_file_path")})
        print(json.dumps(items))
        return 0
    field = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_get(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx, outcome = _compiled(args, repo_root)
    if not outcome.ok:
        return 1
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    model_linter = _load("model-linter", "model_linter", repo_root)
    manifest = outcome.manifest
    try:
        selected = set(selector_engine.select(manifest, args.select, args.exclude,
                                              repo_root=repo_root))
        findings = model_linter.lint(manifest, _get(ctx.project, "lint"))
    except (selector_engine.SelectorError, model_linter.LintConfigError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 3
    errors = 0
    warnings = 0
    for f in findings:
        if _get(f, "node") not in selected:
            continue
        severity = _get(f, "severity")
        column = _get(f, "column")
        target = _get(f, "node") + ("." + column if column else "")
        print("%s %s %s: %s" % (severity, _get(f, "rule"), target, _get(f, "message")))
        if severity == "error":
            errors += 1
        else:
            warnings += 1
    print("%d error(s), %d warning(s)" % (errors, warnings))
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    package_manager = _load("package-manager", "package_manager", repo_root)
    try:
        installed = package_manager.install(ctx.project, upgrade=args.upgrade,
                                            repo_root=repo_root)
    except package_manager.PackageError as exc:
        sys.stderr.write("%s\n" % exc)
        return 1
    if not installed:
        print("No packages to install")
    for pkg in installed:
        commit = _get(pkg, "commit")
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"),
                                       " " + commit if commit else ""))
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    install_dir = os.path.join(ctx.project_dir, _get(ctx.project, "packages_install_path"))
    for path in (ctx.target_dir, install_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print("Removed %s" % path)
    return 0


def _cmd_schema(args, repo_root):
    model_schema = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(model_schema.json_schema(), indent=2))
    return 0


_VERBS = {
    "parse": _cmd_parse,
    "compile": _cmd_compile,
    "ls": _cmd_ls,
    "lint": _cmd_lint,
    "deps": _cmd_deps,
    "clean": _cmd_clean,
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except SystemExit as exc:
        return 0 if not exc.code else 3
    if args.verb == "schema":
        return _cmd_schema(args, repo_root)
    project_config = _load("project-config", "project_config", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except project_config.ConfigError as exc:
        sys.stderr.write("%s\n" % exc)
        return 3
