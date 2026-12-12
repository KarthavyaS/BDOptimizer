from typing import Optional

from sqlalchemy.orm import Session

from packages.integrations.graphify.client import GraphifyClient
from packages.integrations.graphify.models import GraphEntity, GraphRelationship, RetrieveRequest, RetrieveResult
from packages.platform.models import KnowledgeGraph


def _matches(entity: dict, query: str, entity_types: list[str]) -> bool:
    if entity_types and entity.get("type") not in entity_types:
        return False
    if not query:
        return True
    haystack = " ".join([
        str(entity.get("name", "")),
        str(entity.get("type", "")),
        str(entity.get("attributes", {})),
    ]).lower()
    return query.lower() in haystack


def retrieve_entities(db: Session, org_id: str, payload: RetrieveRequest) -> RetrieveResult:
    client = GraphifyClient()
    request_data = {
        "business_id": payload.business_id,
        "query": payload.query,
        "limit": payload.limit,
        "entity_types": payload.entity_types,
    }

    if client.is_configured():
        try:
            raw = client.retrieve(request_data)
            entities = [GraphEntity(**item) for item in raw.get("entities", [])]
            relationships = [GraphRelationship(**item) for item in raw.get("relationships", [])]
            return RetrieveResult(
                entities=entities[: payload.limit],
                relationships=relationships,
                context=raw.get("context", ""),
            )
        except RuntimeError:
            pass

    graph = {}
    if payload.business_id:
        kg = (db.query(KnowledgeGraph)
              .filter(KnowledgeGraph.org_id == org_id, KnowledgeGraph.business_id == payload.business_id)
              .order_by(KnowledgeGraph.version.desc()).first())
        if kg and kg.graph:
            graph = kg.graph

    all_entities = graph.get("entities", [])
    all_relationships = graph.get("relationships", [])
    filtered = [item for item in all_entities if _matches(item, payload.query, payload.entity_types)]
    filtered = filtered[: payload.limit]
    entity_ids = {item.get("id") for item in filtered}
    relationships = [
        item for item in all_relationships
        if item.get("source") in entity_ids or item.get("target") in entity_ids
    ]

    entities = [GraphEntity(**item) for item in filtered]
    rel_models = [GraphRelationship(**item) for item in relationships]
    context = f"Retrieved {len(entities)} entities and {len(rel_models)} relationships."
    return RetrieveResult(entities=entities, relationships=rel_models, context=context)
