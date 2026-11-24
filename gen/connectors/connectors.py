"""Warehouse connectors: one uniform Connection over every adapter's driver."""

import importlib
import importlib.util
import os
import sys
import time


_DRIVERS = {
    "duckdb": ("duckdb", "duckdb"),
    "postgres": ("psycopg", "psycopg"),
    "redshift": ("redshift_connector", "redshift_connector"),
    "snowflake": ("snowflake.connector", "snowflake-connector-python"),
    "bigquery": ("google.cloud.bigquery", "google-cloud-bigquery"),
    "databricks": ("databricks.sql", "databricks-sql-connector"),
    "sqlserver": ("pyodbc", "pyodbc"),
    "synapse": ("pyodbc", "pyodbc"),
    "fabric": ("pyodbc", "pyodbc"),
    "oracle": ("oracledb", "oracledb"),
}

_STYLES = {
    "duckdb": lambda i: "?",
    "sqlserver": lambda i: "?",
    "synapse": lambda i: "?",
    "fabric": lambda i: "?",
    "postgres": lambda i: "%s",
    "redshift": lambda i: "%s",
    "snowflake": lambda i: "%s",
    "oracle": lambda i: ":%d" % (i + 1),
    "bigquery": lambda i: "@p%d" % i,
    "databricks": lambda i: ":p%d" % i,
}

_TX_MODES = {
    "postgres": "attr",
    "redshift": "attr",
    "databricks": "attr",
    "sqlserver": "attr",
    "synapse": "attr",
    "fabric": "attr",
    "oracle": "attr",
    "snowflake": "method",
    "duckdb": "duckdb",
    "bigquery": "none",
}


class ConnectionFailed(Exception):
    pass


class QueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load_dep(repo_root, slug, modname):
    base = None
    if repo_root:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    pkg_init = os.path.join(base, modname, "__init__.py")
    is_flat = os.path.isfile(flat)
    path = flat if is_flat else pkg_init
    existing = sys.modules.get(modname)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None) or ""
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname,
        path,
        submodule_search_locations=None if is_flat else [os.path.dirname(path)],
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError("unknown adapter type %r" % (adapter_type,))
    return _DRIVERS[adapter_type][1]


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _require(creds, adapter_type, *keys):
    for key in keys:
        if creds.get(key) is None:
            raise ConnectionFailed(
                "%s target is missing required key '%s'" % (adapter_type, key)
            )


def _yes_no(value):
    return "yes" if value else "no"


def _opener(adapter_type, driver, creds, db):
    t = creds.get("connect_timeout")

    if adapter_type == "duckdb":
        def open_duckdb():
            raw = driver.connect(
                database=creds.get("path") or ":memory:",
                read_only=bool(creds.get("read_only")),
            )
            for ext in creds.get("extensions") or []:
                raw.execute("INSTALL %s" % ext)
                raw.execute("LOAD %s" % ext)
            return raw
        return open_duckdb

    if adapter_type == "postgres":
        if creds.get("dsn") is not None:
            return lambda: driver.connect(
                creds["dsn"], application_name="dmt", connect_timeout=t, autocommit=True
            )
        _require(creds, adapter_type, "host")
        kwargs = _present(
            host=creds.get("host"),
            port=creds.get("port") or 5432,
            user=creds.get("user"),
            password=creds.get("password"),
            dbname=db,
            sslmode=creds.get("sslmode"),
            application_name="dmt",
            connect_timeout=t,
            autocommit=True,
        )
        return lambda: driver.connect(**kwargs)

    if adapter_type == "redshift":
        if creds.get("iam"):
            _require(creds, adapter_type, "cluster_identifier")
            kwargs = _present(
                iam=True,
                cluster_identifier=creds.get("cluster_identifier"),
                db_user=creds.get("db_user"),
                region=creds.get("region"),
                profile=creds.get("profile"),
                database=db,
                timeout=t,
            )
        else:
            _require(creds, adapter_type, "host")
            kwargs = _present(
                host=creds.get("host"),
                port=creds.get("port") or 5439,
                user=creds.get("user"),
                password=creds.get("password"),
                database=db,
                timeout=t,
            )
        return lambda: driver.connect(**kwargs)

    if adapter_type == "snowflake":
        _require(creds, adapter_type, "account", "user")
        kwargs = _present(
            account=creds.get("account"),
            user=creds.get("user"),
            password=creds.get("password"),
            private_key_file=creds.get("private_key_path"),
            private_key_file_pwd=creds.get("private_key_passphrase"),
            authenticator=creds.get("authenticator"),
            role=creds.get("role"),
            warehouse=creds.get("warehouse"),
            database=db,
            login_timeout=t,
            autocommit=True,
            session_parameters={"QUERY_TAG": "dmt"},
        )
        return lambda: driver.connect(**kwargs)

    if adapter_type == "bigquery":
        method = creds.get("method") or "oauth"
        project = creds.get("project")
        location = creds.get("location")
        if method == "service-account":
            _require(creds, adapter_type, "keyfile")
            return lambda: driver.Client.from_service_account_json(
                creds["keyfile"], project=project, location=location
            )
        if method == "service-account-json":
            _require(creds, adapter_type, "keyfile_json")
            return lambda: driver.Client.from_service_account_info(
                creds["keyfile_json"], project=project, location=location
            )
        return lambda: driver.Client(project=project, location=location)

    if adapter_type == "databricks":
        _require(creds, adapter_type, "host", "http_path")
        kwargs = _present(
            server_hostname=creds.get("host"),
            http_path=creds.get("http_path"),
            access_token=creds.get("token"),
            client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"),
            catalog=db,
        )
        return lambda: driver.connect(**kwargs)

    if adapter_type in ("sqlserver", "synapse", "fabric"):
        _require(creds, adapter_type, "server")
        encrypt = creds.get("encrypt")
        trust = creds.get("trust_cert")
        parts = [
            "DRIVER={%s}" % (creds.get("driver") or "ODBC Driver 18 for SQL Server"),
            "SERVER=%s,%s" % (creds["server"], creds.get("port") or 1433),
            "DATABASE=%s" % (db,),
            "Encrypt=%s" % _yes_no(True if encrypt is None else encrypt),
            "TrustServerCertificate=%s" % _yes_no(False if trust is None else trust),
        ]
        authentication = creds.get("authentication")
        if not authentication:
            parts.append("UID=%s" % (creds.get("user"),))
            parts.append("PWD=%s" % (creds.get("password"),))
        else:
            parts.append("Authentication=%s" % (authentication,))
            if authentication == "ActiveDirectoryServicePrincipal":
                parts.append("UID=%s" % (creds.get("client_id"),))
                parts.append("PWD=%s" % (creds.get("client_secret"),))
        conn_str = ";".join(parts)
        return lambda: driver.connect(conn_str, timeout=t)

    # oracle
    _require(creds, adapter_type, "user", "password")
    dsn = creds.get("dsn")
    if dsn is None:
        _require(creds, adapter_type, "host", "service_name")
        dsn = "%s:%s/%s" % (creds["host"], creds.get("port") or 1521, creds["service_name"])
    return lambda: driver.connect(
        user=creds["user"], password=creds["password"], dsn=dsn, tcp_connect_timeout=t
    )


def connect(target, *, repo_root=None):
    adapter_type = _get(target, "type")
    creds = dict(_get(target, "credentials") or {})
    db = _get(target, "database")
    module_name, pip_name = _DRIVERS[adapter_type] if adapter_type in _DRIVERS else (
        None, driver_for(adapter_type))
    logmod = _load_dep(repo_root, "dmt-logging", "dmt_logging")
    try:
        driver = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed(
            "install %s to use the %s adapter" % (pip_name, adapter_type)
        ) from None
    opener = _opener(adapter_type, driver, creds, db)
    retries = creds.get("connect_retries")
    retries = 1 if retries is None else int(retries)
    attempt = 0
    while True:
        try:
            raw = opener()
            break
        except Exception as exc:
            if attempt >= retries:
                raise ConnectionFailed(logmod.redact(str(exc))) from None
            time.sleep(2 ** attempt)
            attempt += 1
    mode = _TX_MODES[adapter_type]
    if mode == "attr":
        raw.autocommit = True
    elif mode == "method":
        raw.autocommit(True)
    return Connection(adapter_type, raw, driver, logmod)


def _translate(sql, style):
    out = []
    quote = None
    n = 0
    for ch in sql:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "?":
            out.append(style(n))
            n += 1
            continue
        out.append(ch)
    return "".join(out)


def _bq_type(value):
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    return "STRING"


class Connection:
    def __init__(self, adapter_type, raw, driver, logmod):
        self.adapter_type = adapter_type
        self._raw = raw
        self._driver = driver
        self._log = logmod
        self._tx_mode = _TX_MODES[adapter_type]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def _run(self, sql, params, fetch):
        start = time.monotonic()
        try:
            rows = self._dispatch(sql, params, fetch)
        except Exception as exc:
            duration = int((time.monotonic() - start) * 1000)
            message = self._log.redact(str(exc))
            self._log_run(sql, duration)
            self._log.log(
                "warn",
                "sql.error",
                "sql failed on %s: %s" % (self.adapter_type, message),
                adapter=self.adapter_type,
                sql=sql,
                error=message,
            )
            raise QueryError(sql, message) from None
        duration = int((time.monotonic() - start) * 1000)
        self._log_run(sql, duration)
        return rows

    def _log_run(self, sql, duration):
        self._log.log(
            "debug",
            "sql.run",
            "ran sql on %s" % (self.adapter_type,),
            adapter=self.adapter_type,
            sql=sql,
            duration_ms=duration,
        )

    def _dispatch(self, sql, params, fetch):
        adapter = self.adapter_type
        raw = self._raw
        if adapter == "bigquery":
            if params is None:
                job = raw.query(sql)
            else:
                text = _translate(sql, _STYLES[adapter])
                config = self._driver.QueryJobConfig(
                    query_parameters=[
                        self._driver.ScalarQueryParameter("p%d" % i, _bq_type(v), v)
                        for i, v in enumerate(params)
                    ]
                )
                job = raw.query(text, job_config=config)
            result = job.result()
            if not fetch:
                return None
            return [{k.lower(): v for k, v in row.items()} for row in result]

        is_duckdb = adapter == "duckdb"
        cur = raw if is_duckdb else raw.cursor()
        try:
            if params is None:
                cur.execute(sql)
            else:
                text = _translate(sql, _STYLES[adapter])
                if adapter == "databricks":
                    bound = {"p%d" % i: v for i, v in enumerate(params)}
                else:
                    bound = list(params)
                cur.execute(text, bound)
            if not fetch:
                return None
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        finally:
            if not is_duckdb:
                cur.close()

    def begin(self):
        mode = self._tx_mode
        if mode == "attr":
            self._raw.autocommit = False
        elif mode == "method":
            self._raw.autocommit(False)
        elif mode == "duckdb":
            self._raw.begin()

    def commit(self):
        self._end("commit")

    def rollback(self):
        self._end("rollback")

    def _end(self, name):
        mode = self._tx_mode
        if mode == "none":
            return
        getattr(self._raw, name)()
        if mode == "attr":
            self._raw.autocommit = True
        elif mode == "method":
            self._raw.autocommit(True)

    def close(self):
        self._raw.close()
