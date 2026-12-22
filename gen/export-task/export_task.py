"""dmt export fastapi: write or check the generated API package."""

import argparse
import difflib
import importlib.util
import keyword
import os
import sys


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _module_file(directory, module_name):
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat, False
    return os.path.join(directory, module_name, "__init__.py"), True


def _load(slug, module_name, repo_root):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(str(repo_root), "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root() or "", "gen", slug)
    path, is_package = _module_file(directory, module_name)
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    if is_package:
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _read(path):
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _is_own(text, first_line):
    lines = text.splitlines()
    return bool(lines) and lines[0] == first_line


def _stale(out_dir, names, first_line):
    if not os.path.isdir(out_dir):
        return []
    stale = []
    for entry in sorted(os.listdir(out_dir)):
        full = os.path.join(out_dir, entry)
        if entry in names or not entry.endswith(".py") or not os.path.isfile(full):
            continue
        if _is_own(_read(full), first_line):
            stale.append(entry)
    return stale


def _build_parser(compile_task):
    parser = argparse.ArgumentParser(prog="dmt export")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)
    sub = subparsers.add_parser("fastapi", prog="dmt export fastapi")
    compile_task.add_common_arguments(sub)
    sub.add_argument(
        "--out",
        required=True,
        metavar="DIR",
        help="Directory of the generated package, relative to the project directory; "
        "its name is the package's name",
    )
    sub.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace files that dmt did not generate",
    )
    sub.add_argument(
        "--check",
        action="store_true",
        help="Write nothing; exit 1 with a diff when any file under DIR differs "
        "from what dmt would write",
    )
    return parser, sub


def main(argv, *, repo_root=None):
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser, sub = _build_parser(compile_task)
    try:
        args = parser.parse_args(list(argv)[1:])
        name = os.path.basename(os.path.normpath(args.out))
        if not name.isidentifier() or keyword.iskeyword(name):
            sub.error("--out: %r is not a valid Python package name" % name)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 3
    try:
        return _run(args, compile_task, repo_root)
    except Exception as exc:  # noqa: BLE001
        print("error: %s" % exc, file=sys.stderr)
        return 1


def _run(args, compile_task, repo_root):
    exporter = _load("fastapi-exporter", "fastapi_exporter", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)

    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")

    project = _get(ctx, "project")
    target = _get(ctx, "target")
    quoting = bool(_get(_get(project, "quoting"), "identifier"))
    dialect = registry.get_dialect(
        _get(target, "type"), quoting=quoting, repo_root=repo_root
    )
    bind = getattr(dialect, "bind", None)
    if callable(bind):
        dialect = bind(manifest)

    try:
        files = exporter.export(manifest, dialect, repo_root=repo_root)
    except exporter.ExportError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 3

    first_line = exporter.FIRST_LINE
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    names = set(files)

    def shown(name):
        return os.path.join(args.out, name)

    if args.check:
        failed = False
        for name, text in files.items():
            current = _read(os.path.join(out_dir, name))
            current = "" if current is None else current
            if current != text:
                failed = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True),
                    text.splitlines(keepends=True),
                    fromfile=shown(name),
                    tofile=shown(name) + " (expected)",
                )
                sys.stdout.writelines(diff)
                print("%s is out of date" % shown(name), file=sys.stderr)
        for name in _stale(out_dir, names, first_line):
            failed = True
            print("%s is no longer generated" % shown(name), file=sys.stderr)
        if not failed:
            print("the API package is up to date")
            return 0
        print("run dmt export fastapi to regenerate", file=sys.stderr)
        return 1

    changed = []
    conflicts = []
    for name, text in files.items():
        current = _read(os.path.join(out_dir, name))
        if current == text:
            continue
        changed.append(name)
        if current is not None and not _is_own(current, first_line) and not args.overwrite:
            conflicts.append(name)
    if conflicts:
        for name in conflicts:
            print(
                "error: %s was not generated by dmt; use --overwrite to replace it"
                % shown(name),
                file=sys.stderr,
            )
        return 1

    os.makedirs(out_dir, exist_ok=True)
    for name in changed:
        path = os.path.join(out_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(files[name])
        print(shown(name))
    stale = _stale(out_dir, names, first_line)
    for name in stale:
        os.remove(os.path.join(out_dir, name))
        print("removed %s" % shown(name))
    if not changed and not stale:
        print("the API package is up to date")
    return 0
