import sqlite3

from packages.ingestion.connectors import import_database_table
from packages.ingestion.profiling import normalize_csv_text, profile_csv_text
from packages.ingestion.terminology import validate_relationship


def test_profile_normalize_and_relationship_validation():
    profile = profile_csv_text(
        "work_order,client,units,cycle_minutes\n"
        "ORD-1,ACME,10,12\n"
        "ORD-2,BRIGHT,20,15\n"
    )
    assert profile["quality_score"] >= 0
    assert profile["primary_keys"]
    assert profile["columns"][0]["canonical_name"] == "job"

    normalized, normalized_profile = normalize_csv_text(
        "work_order,client,units\nORD-1,ACME,10\n"
    )
    assert normalized.startswith("job,customer,units")
    assert normalized_profile["quality_score"] >= 0

    relationship = validate_relationship("machine", "job")
    assert relationship["valid"]


def test_database_table_import(tmp_path):
    database = tmp_path / "ingestion.db"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE orders (job_id TEXT, quantity INTEGER)")
    connection.execute("INSERT INTO orders VALUES ('ORD-1', 10)")
    connection.commit()
    connection.close()

    text, metadata = import_database_table(
        f"sqlite:///{database.as_posix()}",
        "orders",
        10,
    )
    assert metadata["row_count"] == 1
    assert "job_id,quantity" in text
