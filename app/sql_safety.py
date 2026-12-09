from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


MAX_ROWS = 500
ALLOWED_TABLES = {"orders"}
BLOCKED_FUNCTIONS = {
    "SLEEP", "PG_SLEEP", "BENCHMARK", "LOAD_FILE", "INTO_OUTFILE", "INTO_DUMPFILE",
    "PG_READ_FILE", "PG_READ_BINARY_FILE", "PG_LS_DIR", "DBLINK", "PG_ADVISORY_LOCK",
}


class SQLRejected(ValueError):
    pass


@dataclass
class CheckedSQL:
    sql: str
    notes: list[str]


def validate_sql(sql: str, dialect: str = "postgres") -> CheckedSQL:
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except ParseError as error:
        raise SQLRejected(f"SQL parse error: {error}") from error
    statements = [statement for statement in statements if statement is not None]
    if len(statements) != 1:
        raise SQLRejected("Only one SQL statement is allowed")

    query = statements[0]
    if not isinstance(query, (exp.Select, exp.Subquery)):
        raise SQLRejected("Only read-only SELECT statements are allowed")
    if query.find(exp.Into):
        raise SQLRejected("SELECT INTO is not allowed")
    cte_names = {cte.alias_or_name.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        name = table.name.lower()
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise SQLRejected(f"Table is outside the demo allowlist: {name}")
        if table.catalog or table.db not in {"", "public"}:
            raise SQLRejected("Qualified tables outside the demo schema are not allowed")
    if query.args.get("locks"):
        raise SQLRejected("Row-locking SELECT statements are not allowed")
    for function in query.find_all(exp.Func):
        if function.sql_name().upper() in BLOCKED_FUNCTIONS:
            raise SQLRejected(f"Expensive or unsafe function is blocked: {function.sql_name()}")
        if isinstance(function, exp.Anonymous) and function.name.upper() in BLOCKED_FUNCTIONS:
            raise SQLRejected(f"Expensive or unsafe function is blocked: {function.name}")
    if query.find(exp.Command):
        raise SQLRejected("Database commands are not allowed")

    notes = []
    limit = query.args.get("limit")
    if limit is None:
        query = query.limit(MAX_ROWS)
        notes.append(f"Injected LIMIT {MAX_ROWS}")
    else:
        try:
            requested = int(limit.expression.this)
        except (AttributeError, TypeError, ValueError):
            raise SQLRejected("LIMIT must be a numeric constant")
        if requested > MAX_ROWS:
            query.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS)))
            notes.append(f"Capped LIMIT at {MAX_ROWS}")
    output_dialect = "sqlite" if dialect == "sqlite" else "postgres"
    return CheckedSQL(query.sql(dialect=output_dialect), notes)
