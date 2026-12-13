import csv
import io
import re
from collections import Counter
from datetime import datetime

from packages.ingestion.terminology import canonical_headers, canonical_term


_UNIT_PATTERN = re.compile(
    r"(kg|kilogram|lb|pound|ton|hour|hr|min|minute|second|usd|eur|unit|piece|batch)",
    re.IGNORECASE,
)


def _infer_type(values: list[str]) -> str:
    non_empty = [value.strip() for value in values if value.strip()]
    if not non_empty:
        return "empty"
    if all(re.fullmatch(r"(true|false|yes|no|0|1)", value, re.I) for value in non_empty):
        return "boolean"
    if all(re.fullmatch(r"[+-]?\d+", value) for value in non_empty):
        return "integer"
    if all(re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value) for value in non_empty):
        return "number"
    parsed_dates = 0
    for value in non_empty:
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%m/%d/%Y"):
            try:
                datetime.strptime(value, fmt)
                parsed_dates += 1
                break
            except ValueError:
                pass
    if parsed_dates == len(non_empty):
        return "date"
    return "string"


def _unit(header: str, values: list[str]) -> str | None:
    text = " ".join([header, *values])
    match = _UNIT_PATTERN.search(text)
    return match.group(1).lower() if match else None


def profile_csv_text(text: str) -> dict:
    reader = csv.reader(io.StringIO(text))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return {
            "row_count": 0,
            "column_count": 0,
            "columns": [],
            "primary_keys": [],
            "foreign_keys": [],
            "relationships": [],
            "quality_score": 0,
            "issues": ["input contains no rows"],
        }

    headers = [header.strip() or f"column_{index + 1}" for index, header in enumerate(rows[0])]
    data_rows = rows[1:]
    normalized_headers = canonical_headers(headers)
    columns = []
    missing_total = 0
    duplicate_total = 0
    type_mismatches = 0

    for index, header in enumerate(headers):
        values = [row[index].strip() if index < len(row) else "" for row in data_rows]
        missing = sum(not value for value in values)
        missing_total += missing
        inferred = _infer_type(values)
        non_empty = [value for value in values if value]
        duplicates = len(non_empty) - len(set(non_empty))
        duplicate_total += duplicates
        if inferred == "string" and any(re.search(r"\d", value) for value in non_empty):
            type_mismatches += 1
        columns.append({
            "name": header,
            "canonical_name": normalized_headers[index],
            "type": inferred,
            "missing_count": missing,
            "missing_percentage": round(missing / len(data_rows) * 100, 2) if data_rows else 0,
            "duplicate_count": duplicates,
            "unique_count": len(set(non_empty)),
            "unit": _unit(header, values),
            "sample_values": non_empty[:3],
        })

    row_counter = Counter(tuple(row) for row in data_rows)
    duplicate_rows = sum(count - 1 for count in row_counter.values() if count > 1)
    primary_keys = []
    foreign_keys = []
    relationships = []
    for index, header in enumerate(headers):
        values = [row[index].strip() if index < len(row) else "" for row in data_rows]
        unique = bool(values) and len(set(values)) == len(values) and all(values)
        normalized = normalized_headers[index]
        identifier_names = {"id", "job", "order", "production_order"}
        if unique and (
            normalized in identifier_names
            or normalized.endswith("_id")
            or normalized.endswith("id")
        ):
            primary_keys.append({
                "column": header,
                "confidence": 0.95 if normalized == "id" else 0.82,
                "reason": "unique non-empty identifier",
            })
        if normalized.endswith("_id") and normalized != "id":
            target = normalized[:-3]
            if target in normalized_headers:
                foreign_keys.append({
                    "column": header,
                    "references": target,
                    "confidence": 0.82,
                })
                relationships.append({
                    "source": header,
                    "target": target,
                    "type": "references",
                    "validated": True,
                })

    for left in range(len(headers)):
        for right in range(left + 1, len(headers)):
            left_values = {row[left].strip() for row in data_rows if left < len(row) and row[left].strip()}
            right_values = {row[right].strip() for row in data_rows if right < len(row) and row[right].strip()}
            overlap = left_values & right_values
            if overlap and len(overlap) >= 2:
                relationships.append({
                    "source": headers[left],
                    "target": headers[right],
                    "type": "shares_values",
                    "validated": bool(overlap),
                    "overlap_count": len(overlap),
                })

    total_cells = len(data_rows) * len(headers)
    missing_rate = missing_total / total_cells if total_cells else 0
    duplicate_rate = duplicate_rows / len(data_rows) if data_rows else 0
    quality_score = max(
        0,
        round(100 - (missing_rate * 45) - (duplicate_rate * 35) - (type_mismatches * 5)),
    )
    issues = []
    if missing_rate:
        issues.append(f"{missing_total} missing values detected")
    if duplicate_rows:
        issues.append(f"{duplicate_rows} duplicate rows detected")
    if type_mismatches:
        issues.append(f"{type_mismatches} mixed-type columns detected")

    return {
        "row_count": len(data_rows),
        "column_count": len(headers),
        "columns": columns,
        "primary_keys": primary_keys,
        "foreign_keys": foreign_keys,
        "relationships": relationships,
        "quality_score": quality_score,
        "issues": issues,
        "canonical_headers": normalized_headers,
    }


def normalize_csv_text(text: str) -> tuple[str, dict]:
    reader = csv.reader(io.StringIO(text))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ValueError("CSV input is empty")
    headers = canonical_headers(rows[0])
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows[1:])
    normalized = output.getvalue()
    return normalized, profile_csv_text(normalized)
