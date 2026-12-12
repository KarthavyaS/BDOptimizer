import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from packages.integrations.graphify.client import GraphifyClient
from packages.integrations.graphify.models import GraphEntity, GraphRelationship, IndexRequest, IndexResult
from packages.platform.audit import log_action
from packages.platform.models import Business, KnowledgeGraph


def _next_version(db: Session, business_id: str) -> int:
    last = (db.query(KnowledgeGraph)
            .filter(KnowledgeGraph.business_id == business_id)
            .order_by(KnowledgeGraph.version.desc()).first())
    return (last.version + 1) if last else 1


def _validate_graph_items(raw_entities, raw_relationships):
    entities = []
    for item in raw_entities or []:
        if not isinstance(item, dict):
            raise ValueError("invalid entity in graphify response")
        entities.append(GraphEntity(**item))
    relationships = []
    for item in raw_relationships or []:
        if not isinstance(item, dict):
            raise ValueError("invalid relationship in graphify response")
        relationships.append(GraphRelationship(**item))
    return entities, relationships


def index_documents(db: Session, org_id: str, payload: IndexRequest) -> IndexResult:
    client = GraphifyClient()
    request_data = {
        "business_id": payload.business_id,
        "org_id": org_id,
        "documents": [doc.model_dump() for doc in payload.documents],
        "schema": payload.schema_info.model_dump() if payload.schema_info else None,
    }

    raw = client.index(request_data)
    if not isinstance(raw, dict):
        raise ValueError("graphify index response must be a JSON object")

    entities, relationships = _validate_graph_items(
        raw.get("entities", []), raw.get("relationships", [])
    )

    provider = raw.get("provider", "mock" if not client.is_configured() else "graphify")
    mode = raw.get("mode", client.mode)
    graph_id: Optional[str] = None
    provenance = {
        "provider": provider,
        "mode": mode,
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "org_id": org_id,
        "business_id": payload.business_id,
        "document_count": len(payload.documents),
        "source_refs": sorted({ref for e in entities for ref in (e.source_refs or [])}),
    }

    if payload.business_id:
        business = (db.query(Business)
                    .filter(Business.id == payload.business_id, Business.org_id == org_id)
                    .first())
        if not business:
            raise ValueError("business not found for org")
        version = _next_version(db, payload.business_id)
        graph = {
            "entities": [entity.model_dump() for entity in entities],
            "relationships": [relationship.model_dump() for relationship in relationships],
            "provenance": provenance,
            "version": version,
        }
        kg = KnowledgeGraph(
            org_id=org_id,
            business_id=payload.business_id,
            version=version,
            graph=graph,
        )
        db.add(kg)
        db.commit()
        db.refresh(kg)
        graph_id = kg.id
        log_action(org_id, None, "graphify.index", "knowledge_graph", graph_id,
                   {"business_id": payload.business_id, "version": version, "provider": provider})

    return IndexResult(
        business_id=payload.business_id,
        graph_id=graph_id,
        status="completed",
        provider=provider,
        mode=mode,
        entities=entities,
        relationships=relationships,
        provenance=provenance,
    )