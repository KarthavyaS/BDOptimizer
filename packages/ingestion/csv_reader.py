
import csv
from pathlib import Path
from typing import Any


def read_csv(file_path: str | Path) -> list[dict[str, Any]]:
    """
    Read a CSV file and return its records as dictionaries.
    """

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    if not path.is_file():
        raise ValueError(f"Path is not a file: {path}")

    if path.suffix.lower() != ".csv":
        raise ValueError("Only CSV files are supported.")

    with path.open(
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:
            raise ValueError("CSV file must contain headers.")

        headers = [header.strip() for header in reader.fieldnames]

        if any(not header for header in headers):
            raise ValueError("CSV headers cannot be empty.")

        if len(headers) != len(set(headers)):
            raise ValueError("Duplicate CSV headers are not allowed.")

        records = []

        for row_number, row in enumerate(reader, start=2):

            if None in row:
                raise ValueError(
                    f"Row {row_number} contains more values than headers."
                )

            record = {
                key.strip(): value.strip() if value is not None else ""
                for key, value in row.items()
            }

            records.append(record)

        return records
