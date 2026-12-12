import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from packages.integrations.graphify.client import GraphifyClient
from packages.integrations.graphify.models import GraphEntity, GraphRelationship, IndexRequest, IndexResult
from packages.platform.models import Business, KnowledgeGraph


def _next_version(db: Session, business_id: str) -> int:
    last = (db.query(KnowledgeGraph)
            .filter(KnowledgeGraph.business_id == business_id)
            .order_by(KnowledgeGraph.version.desc()).first())
    return (last.version + 1) if last else 1


def _mock_index(payload: dict) -> dict:
    entities = []
    relationships = []
    for doc in payload.get("documents", []):
        entities.append({
            "id": str(uuid.uuid4()),
            "type": "Document",
            "name": doc.get("name", "document"),
            "attributes": {"document_type": doc.get("type", "text")},
            "evidence": [doc.get("name", "document")],
        })
    schema = payload.get("schema") or {}
    for table in schema.get("tables", []):
        table_name = table.get("name", "table")
        entities.append({
            "id": str(uuid.uuid4()),
            "type": "Table",
            "name": table_name,
            "attributes": table,
            "evidence": [table_name],
        })
    for rel in schema.get("relationships", []):
        relationships.append({
            "source": rel.get("source", ""),
            "target": rel.get("target", ""),
            "type": rel.get("type", "related_to"),
            "evidence": rel.get("evidence", []),
        })
    return {"entities": entities, "relationships": relationships}


def index_documents(db: Session, org_id: str, payload: IndexRequest) -> IndexResult:
    client = GraphifyClient()
    request_data = {
        "business_id": payload.business_id,
        "documents": [doc.model_dump() for doc in payload.documents],
        "schema": payload.schema_info.model_dump() if payload.schema_info else None,
    }

    if client.is_configured():
        try:
            raw = client.index(request_data)
        except RuntimeError:
            raw = _mock_index(request_data)
    else:
        raw = _mock_index(request_data)

    entities = [GraphEntity(**item) for item in raw.get("entities", [])]
    relationships = [GraphRelationship(**item) for item in raw.get("relationships", [])]
    graph = {
        "entities": [entity.model_dump() for entity in entities],
        "relationships": [relationship.model_dump() for relationship in relationships],
    }

    graph_id: Optional[str] = None
    if payload.business_id:
        business = (db.query(Business)
                    .filter(Business.id == payload.business_id, Business.org_id == org_id)
                    .first())
        if business:
            kg = KnowledgeGraph(
                org_id=org_id,
                business_id=payload.business_id,
                version=_next_version(db, payload.business_id),
                graph=graph,
            )
            db.add(kg)
            db.commit()
            db.refresh(kg)
            graph_id = kg.id

    return IndexResult(
        business_id=payload.business_id,
        graph_id=graph_id,
        status="completed",
        entities=entities,
        relationships=relationships,
    )
