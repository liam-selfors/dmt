"""ERD graph: nodes and edges for diagrams and the docs viewer."""

__all__ = ["build_graph"]


def _g(obj, key, default=None):
    """Dual dict-or-attribute access; a missing or null value yields default."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        value = obj.get(key)
    else:
        value = getattr(obj, key, None)
    return default if value is None else value


def _relation_key(node):
    database = _g(node, "database")
    schema = _g(node, "schema")
    name = _g(node, "name")
    if database:
        return "%s.%s.%s" % (database, schema, name)
    return "%s.%s" % (schema, name)


def _dbt_value(entry):
    return {
        "sources": list(_g(entry, "sources", [])),
        "models": list(_g(entry, "models", [])),
    }


def _empty_dbt():
    return {"sources": [], "models": []}


def build_graph(manifest, *, plan=None, dbt_links=None):
    nodes_map = _g(manifest, "nodes", {})

    entries = []
    for key, node in nodes_map.items():
        if _g(node, "resource_type") not in ("entity", "source"):
            continue
        entries.append((_g(node, "unique_id", key), node))
    node_ids = set(nid for nid, _ in entries)

    changes = {}
    dropped = []
    enforcement = {}
    if plan is not None:
        for step in _g(plan, "steps", []):
            kind = _g(step, "kind")
            if kind == "drop_table":
                dropped.append(_g(step, "relation_key"))
                continue
            uid = _g(step, "unique_id")
            if kind == "create_table":
                changes[uid] = "added"
            elif changes.get(uid) != "added":
                changes[uid] = "changed"
        enforcement = _g(plan, "enforcement", {})

    graph_nodes = []
    graph_edges = []
    for nid, node in entries:
        pk_cols = set(_g(_g(node, "primary_key"), "columns", []))
        unique_cols = set()
        for uk in _g(node, "unique_keys", []):
            cols = _g(uk, "columns", [])
            if len(cols) == 1:
                unique_cols.add(cols[0])
        fks = _g(node, "foreign_keys", [])
        fk_cols = set()
        for fk in fks:
            fk_cols.update(_g(fk, "columns", []))

        columns = []
        for col in _g(node, "columns", []):
            cname = _g(col, "name")
            columns.append({
                "name": cname,
                "type": _g(col, "type"),
                "nullable": _g(col, "nullable", True),
                "pk": cname in pk_cols,
                "fk": cname in fk_cols,
                "unique": cname in unique_cols,
                "description": _g(col, "description", ""),
                "classification": _g(col, "classification"),
            })

        graph_nodes.append({
            "id": nid,
            "name": _g(node, "name"),
            "schema": _g(node, "schema"),
            "database": _g(node, "database"),
            "package": _g(node, "package"),
            "resource_type": _g(node, "resource_type"),
            "relation_key": _relation_key(node),
            "subject_area": _g(node, "subject_area"),
            "tags": list(_g(node, "tags", [])),
            "owner": _g(node, "owner"),
            "description": _g(node, "description", ""),
            "columns": columns,
            "change": changes.get(nid),
            "dbt": _empty_dbt(),
        })

        child_modes = _g(enforcement, nid, {})
        for fk in fks:
            target = _g(fk, "ref_unique_id")
            if target not in node_ids:
                continue
            fname = _g(fk, "name")
            graph_edges.append({
                "id": "%s|%s" % (nid, fname),
                "source": nid,
                "target": target,
                "name": fname,
                "columns": list(_g(fk, "columns", [])),
                "referenced_columns": list(_g(fk, "referenced_columns", [])),
                "cardinality": _g(fk, "cardinality", "many_to_one"),
                "optional": _g(fk, "optional", False),
                "mode": _g(child_modes, fname),
                "change": None,
            })

    for rk in dropped:
        parts = rk.split(".")
        graph_nodes.append({
            "id": "dropped:%s" % rk,
            "name": parts[-1],
            "schema": parts[-2],
            "database": None,
            "package": None,
            "resource_type": "entity",
            "relation_key": rk,
            "subject_area": None,
            "tags": [],
            "owner": None,
            "description": "",
            "columns": [],
            "change": "dropped",
            "dbt": _empty_dbt(),
        })

    if dbt_links is not None:
        for gn in graph_nodes:
            entry = _g(dbt_links, gn["relation_key"])
            if entry is not None:
                gn["dbt"] = _dbt_value(entry)

    graph_nodes.sort(key=lambda n: n["id"])
    graph_edges.sort(key=lambda e: e["id"])

    def _distinct(field):
        return sorted(set(n[field] for n in graph_nodes if n[field] is not None))

    return {
        "nodes": graph_nodes,
        "edges": graph_edges,
        "subject_areas": _distinct("subject_area"),
        "schemas": _distinct("schema"),
        "packages": _distinct("package"),
    }
