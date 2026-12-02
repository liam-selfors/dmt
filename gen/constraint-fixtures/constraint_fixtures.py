"""Constraint fixtures: prove that bad rows cannot get in unnoticed.

Fixture files name rows that should be rejected by the database, caught by
an integrity test, or accepted.  Each fixture's rows are inserted inside a
transaction that is always rolled back, and the outcome is classified
against the fixture's expectation.
"""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml


NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
FILE_KEYS = ("version", "fixtures")
FIXTURE_KEYS = ("name", "description", "setup", "insert", "expect", "constraint")
REQUIRED_FIXTURE_KEYS = ("name", "insert", "expect")
EXPECTS = ("rejected", "caught", "rejected_or_caught", "accepted")
NO_TRANSACTION_ADAPTERS = ("bigquery", "databricks")


class FixtureError(ValueError):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


@dataclass
class Fixture:
    name: str = None
    path: str = None
    description: str = ""
    setup: List[str] = field(default_factory=list)
    inserts: List[Dict[str, Any]] = field(default_factory=list)
    expect: str = None
    constraint: Optional[str] = None


@dataclass
class FixtureResult:
    name: str = None
    path: str = None
    expect: str = None
    outcome: Optional[str] = None
    caught_by: List[str] = field(default_factory=list)
    status: str = None
    message: str = ""


@dataclass
class FixtureRun:
    results: List[FixtureResult] = field(default_factory=list)
    summary: Dict[str, int] = field(default_factory=dict)
    status: str = None


# ---------------------------------------------------------------------------
# helpers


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


def _load_dependency(repo_root, slug, module_name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        pkg_dir = os.path.join(base, module_name)
        path = os.path.join(pkg_dir, "__init__.py")
        search = [pkg_dir]
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _error_text(exc):
    lines = str(exc).splitlines()
    return lines[0].strip() if lines else ""


# ---------------------------------------------------------------------------
# loading


def _entities(manifest):
    nodes = _get(manifest, "nodes") or {}
    return [n for n in nodes.values() if _get(n, "resource_type") == "entity"]


def _resolve_entity(key, entities, bad):
    k = key.lower()
    if "." in key:
        matches = [
            n for n in entities
            if "{}.{}".format(_get(n, "schema"), _get(n, "name")).lower() == k
        ]
    else:
        matches = [n for n in entities if str(_get(n, "name")).lower() == k]
    if not matches:
        bad("unknown entity {}".format(key))
        return None
    if len(matches) > 1:
        bad("ambiguous entity {}: {}".format(
            key, ", ".join(sorted(_get(n, "unique_id") for n in matches))))
        return None
    return matches[0]


def _check_fixture(raw, pos, rel, entities, problems):
    if not isinstance(raw, dict):
        problems.append("{}: #{}: must be a mapping".format(rel, pos))
        return None
    name = raw.get("name")
    valid_name = isinstance(name, str) and NAME_RE.fullmatch(name) is not None
    label = name if valid_name else "#{}".format(pos)

    def bad(problem):
        problems.append("{}: {}: {}".format(rel, label, problem))

    for key in raw:
        if key not in FIXTURE_KEYS:
            bad("unknown key {}".format(key))
    for key in REQUIRED_FIXTURE_KEYS:
        if key not in raw:
            bad("missing required key {}".format(key))
    if "name" in raw:
        if not isinstance(name, str):
            bad("name must be a string")
        elif not valid_name:
            bad("invalid name {}".format(name))
    description = raw.get("description", "")
    if not isinstance(description, str):
        bad("description must be a string")
    setup = raw.get("setup", [])
    if not isinstance(setup, list):
        bad("setup must be a list")
        setup = []
    if "expect" in raw and raw["expect"] not in EXPECTS:
        bad("expect must be one of rejected, caught, rejected_or_caught, accepted")
    constraint = raw.get("constraint")
    if "constraint" in raw and not isinstance(constraint, str):
        bad("constraint must be a string")

    inserts = []
    if "insert" in raw:
        insert = raw["insert"]
        if not isinstance(insert, dict) or not insert:
            bad("insert must be a mapping")
        else:
            for key, rows in insert.items():
                node = _resolve_entity(str(key), entities, bad)
                if not isinstance(rows, list) or not rows:
                    bad("{} must be a list".format(key))
                    continue
                columns = {}
                if node is not None:
                    for col in _get(node, "columns") or []:
                        columns.setdefault(str(_get(col, "name")).lower(), _get(col, "name"))
                out_rows = []
                for row in rows:
                    if not isinstance(row, dict) or not row:
                        bad("{} must be a mapping".format(key))
                        continue
                    out = {}
                    for ck, value in row.items():
                        colname = str(ck)
                        if node is not None:
                            match = columns.get(colname.lower())
                            if match is None:
                                bad("unknown column {} of {}".format(ck, _get(node, "name")))
                            else:
                                colname = match
                        if isinstance(value, (list, dict)):
                            bad("value of {} must be a scalar or null".format(colname))
                        out[colname] = value
                    out_rows.append(out)
                inserts.append({
                    "unique_id": _get(node, "unique_id") if node is not None else None,
                    "rows": out_rows,
                })

    return {
        "rel": rel,
        "name": name if valid_name else None,
        "setup": setup,
        "fixture": Fixture(
            name=name,
            path=rel,
            description=description,
            setup=list(setup),
            inserts=inserts,
            expect=raw.get("expect"),
            constraint=constraint,
        ),
    }


def load_fixtures(project_dir, fixture_paths, manifest):
    files = set()
    for fixture_path in fixture_paths:
        root = os.path.join(project_dir, fixture_path)
        for dirpath, _dirnames, filenames in os.walk(root):
            for fn in filenames:
                if fn.endswith((".yml", ".yaml")):
                    rel = os.path.relpath(os.path.join(dirpath, fn), project_dir)
                    files.add(rel.replace(os.sep, "/"))

    entities = _entities(manifest)
    problems = []
    records = []
    seen_names = []
    for rel in sorted(files):
        with open(os.path.join(project_dir, rel), encoding="utf-8") as fh:
            try:
                data = yaml.safe_load(fh)
            except yaml.YAMLError as exc:
                problems.append("{}: does not parse: {}".format(rel, exc))
                continue
        if not isinstance(data, dict):
            problems.append("{}: must be a mapping".format(rel))
            continue
        for key in data:
            if key not in FILE_KEYS:
                problems.append("{}: unknown key {}".format(rel, key))
        for key in FILE_KEYS:
            if key not in data:
                problems.append("{}: missing required key {}".format(rel, key))
        if "version" in data and data["version"] != 1:
            problems.append("{}: version must be 1".format(rel))
        if "fixtures" not in data:
            continue
        fixtures = data["fixtures"]
        if not isinstance(fixtures, list):
            problems.append("{}: fixtures must be a list".format(rel))
            continue
        for pos, raw in enumerate(fixtures, 1):
            record = _check_fixture(raw, pos, rel, entities, problems)
            if record is None:
                continue
            name = record["name"]
            if name is not None:
                if name in seen_names:
                    problems.append("{}: {}: duplicate fixture name {}".format(rel, name, name))
                    record["name"] = None
                else:
                    seen_names.append(name)
            records.append(record)

    by_name = {r["name"]: r for r in records if r["name"] is not None}
    graph = {}
    for record in records:
        label = record["fixture"].name if record["name"] is not None else None
        known = []
        for s in record["setup"]:
            if s in seen_names:
                known.append(s)
            else:
                problems.append("{}: {}: unknown setup fixture {}".format(
                    record["rel"], label if label is not None else record["fixture"].name, s))
        if record["name"] is not None:
            graph[record["name"]] = known

    state = {}

    def visit(n, stack):
        st = state.get(n)
        if st == "done":
            return
        if st == "active":
            cycle = stack[stack.index(n):] + [n]
            problems.append("{}: {}: setup cycle {}".format(
                by_name[cycle[0]]["rel"], cycle[0], " -> ".join(cycle)))
            return
        state[n] = "active"
        stack.append(n)
        for s in graph[n]:
            visit(s, stack)
        stack.pop()
        state[n] = "done"

    for n in graph:
        visit(n, [])

    if problems:
        raise FixtureError(problems)
    return [r["fixture"] for r in records]


# ---------------------------------------------------------------------------
# running


def _insert_fixture(fixture, nodes, connection, dialect):
    for ins in _get(fixture, "inserts"):
        node = nodes[_get(ins, "unique_id")]
        for row in _get(ins, "rows"):
            cols = list(row)
            sql = "INSERT INTO {} ({}) VALUES ({})".format(
                dialect.relation(node),
                ", ".join(dialect.quote_identifier(c) for c in cols),
                ", ".join("?" for _ in cols),
            )
            connection.execute(sql, [row[c] for c in cols])


def _setup_order(fixture, by_name):
    order = []
    seen = set()

    def expand(name):
        if name in seen:
            return
        seen.add(name)
        for s in _get(by_name[name], "setup"):
            expand(s)
        order.append(name)

    for s in _get(fixture, "setup"):
        expand(s)
    return order


def _result(fixture, outcome, caught_by, status, message):
    return FixtureResult(
        name=_get(fixture, "name"),
        path=_get(fixture, "path"),
        expect=_get(fixture, "expect"),
        outcome=outcome,
        caught_by=caught_by,
        status=status,
        message=message,
    )


def _classify(fixture, outcome, error, caught_by, caught_tests, connection, dialect):
    expect = _get(fixture, "expect")
    constraint = _get(fixture, "constraint")
    names = ", ".join(caught_by)
    if outcome == "rejected":
        if expect not in ("rejected", "rejected_or_caught"):
            return _result(fixture, outcome, [], "fail",
                           "rejected by the database: {}".format(error))
        message = "rejected: {}".format(error)
        if constraint is not None:
            capabilities = _get(dialect, "capabilities")
            if _get(capabilities, "constraint_names"):
                if constraint.lower() not in error.lower():
                    return _result(fixture, outcome, [], "fail",
                                   "rejected, but the error does not name {}: {}".format(
                                       constraint, error))
            else:
                message += " (constraint not checked: {} does not report constraint names)".format(
                    _get(connection, "adapter_type"))
        return _result(fixture, outcome, [], "pass", message)
    if outcome == "caught":
        if expect == "rejected":
            return _result(fixture, outcome, caught_by, "fail",
                           "not rejected by the database; caught by {}".format(names))
        if expect == "accepted":
            return _result(fixture, outcome, caught_by, "fail", "caught by {}".format(names))
        if constraint is not None and not any(
                str(_get(t, "constraint")).lower() == constraint.lower() for t in caught_tests):
            return _result(fixture, outcome, caught_by, "fail",
                           "caught by {}, none of them {}".format(names, constraint))
        return _result(fixture, outcome, caught_by, "pass", "caught by {}".format(names))
    if expect == "accepted":
        return _result(fixture, outcome, [], "pass", "accepted")
    return _result(fixture, outcome, [], "fail", "accepted and not caught")


def _run_one(fixture, by_name, manifest, modes, connection, dialect, repo_root):
    integrity_tests = _load_dependency(repo_root, "integrity-tests", "integrity_tests")
    nodes = _get(manifest, "nodes")
    connection.begin()
    for name in _setup_order(fixture, by_name):
        try:
            _insert_fixture(by_name[name], nodes, connection, dialect)
        except Exception as exc:
            return _result(fixture, None, [], "error",
                           "setup fixture {} was rejected: {}".format(name, _error_text(exc)))
    uids = [_get(ins, "unique_id") for ins in _get(fixture, "inserts")]
    tests = integrity_tests.build_tests(manifest, modes, dialect, select=uids, include_native=True)
    baseline_run = integrity_tests.run_tests(tests, connection, dialect, sample_size=1)
    baseline = {}
    for r in _get(baseline_run, "results"):
        if _get(r, "status") != "error":
            baseline[_get(r, "name")] = _get(r, "failures")
    try:
        _insert_fixture(fixture, nodes, connection, dialect)
    except Exception as exc:
        return _classify(fixture, "rejected", _error_text(exc), [], [], connection, dialect)
    second = integrity_tests.run_tests(tests, connection, dialect, sample_size=1)
    caught_tests = [
        r for r in _get(second, "results")
        if _get(r, "status") == "fail"
        and _get(r, "failures") > baseline.get(_get(r, "name"), 0)
    ]
    caught_by = [_get(r, "name") for r in caught_tests]
    outcome = "caught" if caught_by else "accepted"
    return _classify(fixture, outcome, None, caught_by, caught_tests, connection, dialect)


def run_fixtures(fixtures, manifest, modes, connection, dialect, *, select=None, repo_root=None):
    dialect.bind(manifest)
    by_name = {}
    for f in fixtures:
        by_name.setdefault(_get(f, "name"), f)
    adapter = _get(connection, "adapter_type")
    results = []
    for fixture in fixtures:
        if select is not None and not any(
                _get(ins, "unique_id") in select for ins in _get(fixture, "inserts")):
            continue
        if adapter in NO_TRANSACTION_ADAPTERS:
            results.append(_result(
                fixture, None, [], "error",
                "fixtures need a transaction to roll back, which dmt does not use on {}".format(
                    adapter)))
            continue
        try:
            result = _run_one(fixture, by_name, manifest, modes, connection, dialect, repo_root)
        except Exception as exc:
            result = _result(fixture, None, [], "error", str(exc))
        finally:
            try:
                connection.rollback()
            except Exception:
                pass
        results.append(result)

    summary = {"pass": 0, "fail": 0, "error": 0}
    for r in results:
        summary[r.status] += 1
    status = "pass" if all(r.status == "pass" for r in results) else "fail"
    return FixtureRun(results=results, summary=summary, status=status)
