from sqlalchemy import MetaData, Table, create_engine, select


def import_database_table(database_url: str, table_name: str, limit: int = 1000) -> tuple[str, dict]:
    if not database_url.strip():
        raise ValueError("database URL is required")
    if not table_name.strip():
        raise ValueError("table name is required")
    limit = max(1, min(limit, 10000))
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=engine)
        statement = select(table).limit(limit)
        with engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        headers = list(table.columns.keys())
        lines = [",".join(headers)]
        for row in rows:
            values = ["" if row.get(header) is None else str(row.get(header)) for header in headers]
            lines.append(",".join('"' + value.replace('"', '""') + '"' for value in values))
        return "\n".join(lines), {
            "database": engine.url.get_backend_name(),
            "table": table_name,
            "row_count": len(rows),
            "column_count": len(headers),
        }
    finally:
        engine.dispose()
