"""ERD graph: builds the entity-relationship graph used by diagrams and the docs viewer."""


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        value = obj.get(key)
    else:
        value = getattr(obj, key, None)
    return default if value is None else value


def _relation_key(database, schema, name):
    if database:
        return "%s.%s.%s" % (database, schema, name)
    return "%s.%s" % (schema, name)


def _default_dbt():
    return {"sources": [], "models": []}


def build_graph(manifest, *, plan=None, dbt_links=None):
    manifest_nodes = _get(manifest, "nodes", {})
    all_ids = set()
    graph_inputs = []
    for key, raw in manifest_nodes.items():
        node_id = _get(raw, "unique_id", key)
        all_ids.add(node_id)
        if _get(raw, "resource_type") in ("entity", "source"):
            graph_inputs.append((node_id, raw))

    enforcement = _get(plan, "enforcement", {}) if plan is not None else {}
    kinds_by_id = {}
    dropped_nodes = []
    if plan is not None:
        for step in _get(plan, "steps", []):
            kind = _get(step, "kind")
            kinds_by_id.setdefault(_get(step, "unique_id"), set()).add(kind)
            if kind == "drop_table":
                rk = _get(step, "relation_key")
                parts = rk.split(".")
                dropped_nodes.append({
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
                    "dbt": _default_dbt(),
                })

    nodes = []
    edges = []
    subject_areas = set()
    schemas = set()
    packages = set()
    for node_id, raw in graph_inputs:
        pk_cols = set(_get(_get(raw, "primary_key", {}), "columns", []))
        unique_cols = set()
        for uk in _get(raw, "unique_keys", []):
            uk_cols = _get(uk, "columns", [])
            if len(uk_cols) == 1:
                unique_cols.add(uk_cols[0])
        foreign_keys = _get(raw, "foreign_keys", [])
        fk_cols = set()
        for fk in foreign_keys:
            fk_cols.update(_get(fk, "columns", []))

        columns = []
        for col in _get(raw, "columns", []):
            col_name = _get(col, "name")
            columns.append({
                "name": col_name,
                "type": _get(col, "type"),
                "nullable": _get(col, "nullable", True),
                "pk": col_name in pk_cols,
                "fk": col_name in fk_cols,
                "unique": col_name in unique_cols,
                "description": _get(col, "description", ""),
                "classification": _get(col, "classification"),
            })

        name = _get(raw, "name")
        schema = _get(raw, "schema")
        database = _get(raw, "database")
        package = _get(raw, "package")
        subject_area = _get(raw, "subject_area")

        kinds = kinds_by_id.get(node_id, set())
        if "create_table" in kinds:
            change = "added"
        elif kinds:
            change = "changed"
        else:
            change = None

        nodes.append({
            "id": node_id,
            "name": name,
            "schema": schema,
            "database": database,
            "package": package,
            "resource_type": _get(raw, "resource_type"),
            "relation_key": _relation_key(database, schema, name),
            "subject_area": subject_area,
            "tags": list(_get(raw, "tags", [])),
            "owner": _get(raw, "owner"),
            "description": _get(raw, "description", ""),
            "columns": columns,
            "change": change,
            "dbt": _default_dbt(),
        })
        if subject_area is not None:
            subject_areas.add(subject_area)
        if schema is not None:
            schemas.add(schema)
        if package is not None:
            packages.add(package)

        node_enforcement = _get(enforcement, node_id, {})
        for fk in foreign_keys:
            target = _get(fk, "ref_unique_id")
            if target not in all_ids:
                continue
            fk_name = _get(fk, "name")
            edges.append({
                "id": "%s|%s" % (node_id, fk_name),
                "source": node_id,
                "target": target,
                "name": fk_name,
                "columns": list(_get(fk, "columns", [])),
                "referenced_columns": list(_get(fk, "referenced_columns", [])),
                "cardinality": _get(fk, "cardinality", "many_to_one"),
                "optional": _get(fk, "optional", False),
                "mode": _get(node_enforcement, fk_name),
                "change": None,
            })

    nodes.extend(dropped_nodes)
    if dbt_links is not None:
        for node in nodes:
            link = dbt_links.get(node["relation_key"])
            if link is not None:
                node["dbt"] = link

    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": sorted(subject_areas),
        "schemas": sorted(schemas),
        "packages": sorted(packages),
    }
