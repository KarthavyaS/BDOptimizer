from packages.integrations.graphify.models import CanonicalEntity, MapResult


TYPE_MAP = {
    "company": "Company",
    "organization": "Company",
    "machine": "Machine",
    "equipment": "Machine",
    "employee": "Employee",
    "worker": "Employee",
    "job": "Job",
    "work_order": "Job",
    "operation": "Operation",
    "process": "Operation",
    "product": "Product",
    "item": "Product",
    "material": "Material",
    "raw_material": "Material",
    "customer": "Customer",
    "client": "Customer",
    "supplier": "Supplier",
    "vendor": "Supplier",
    "shift": "Shift",
    "maintenance": "MaintenanceWindow",
    "maintenance_window": "MaintenanceWindow",
    "route": "ProductionRoute",
    "production_route": "ProductionRoute",
}


def _canonical_type(entity_type: str) -> str | None:
    return TYPE_MAP.get(entity_type.strip().lower().replace(" ", "_"))


def map_to_canonical(extracted: dict) -> MapResult:
    canonical = []
    unmapped = []
    for entity in extracted.get("entities", []):
        entity_type = str(entity.get("type", ""))
        canonical_type = _canonical_type(entity_type)
        if canonical_type:
            canonical.append(CanonicalEntity(
                entity_type=canonical_type,
                id=str(entity.get("id", "")),
                name=str(entity.get("name", "")),
                attributes=entity.get("attributes", {}) or {},
                source_entities=[str(entity.get("id", ""))],
            ))
        else:
            unmapped.append(entity)
    return MapResult(canonical=canonical, unmapped=unmapped)
