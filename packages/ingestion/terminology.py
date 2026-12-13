import re


TERMINOLOGY = {
    "company": ["company", "organization", "org"],
    "customer": ["customer", "client", "account", "buyer"],
    "supplier": ["supplier", "vendor", "provider"],
    "machine": ["machine", "equipment", "work_center", "workcenter", "station"],
    "employee": ["employee", "worker", "operator", "staff"],
    "job": ["job", "work_order", "order", "production_order"],
    "operation": ["operation", "process", "routing_step", "step"],
    "product": ["product", "item", "part", "sku"],
    "material": ["material", "raw_material", "component"],
    "shift": ["shift", "shift_window", "shift_calendar"],
    "maintenance_window": ["maintenance", "maintenance_window", "downtime"],
    "production_route": ["route", "production_route", "routing"],
}


def normalize_term(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def canonical_term(value: str) -> str:
    term = normalize_term(value)
    for canonical, aliases in TERMINOLOGY.items():
        if term == canonical or term in aliases:
            return canonical
    return term


def canonical_headers(headers: list[str]) -> list[str]:
    return [canonical_term(header) for header in headers]


def validate_relationship(source: str, target: str) -> dict:
    source_term = canonical_term(source)
    target_term = canonical_term(target)
    valid = source_term in TERMINOLOGY and target_term in TERMINOLOGY
    return {
        "source": source,
        "target": target,
        "source_canonical": source_term,
        "target_canonical": target_term,
        "valid": valid,
        "reason": "recognized business entities" if valid else "unknown business entity",
    }
