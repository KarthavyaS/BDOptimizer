from typing import Any, Optional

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
        " ".join(entity.get("evidence", []) or []),
        " ".join(entity.get("source_refs", []) or []),
    ]).lower()
    return query.lower() in haystack


def _validate_items(raw_entities, raw_relationships):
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


def _db_fallback(db: Session, org_id: str, payload: RetrieveRequest) -> RetrieveResult:
    graph = {}
    if payload.business_id:
        kg = (db.query(KnowledgeGraph)
              .filter(KnowledgeGraph.org_id == org_id, KnowledgeGraph.business_id == payload.business_id)
              .order_by(KnowledgeGraph.version.desc()).first())
        if kg and kg.graph:
            graph = kg.graph

    all_entities = graph.get("entities", []) or []
    all_relationships = graph.get("relationships", []) or []
    filtered = [item for item in all_entities if isinstance(item, dict) and _matches(item, payload.query, payload.entity_types)]
    filtered = filtered[: payload.limit]
    entity_ids = {item.get("id") for item in filtered}
    relationships = [
        item for item in all_relationships
        if isinstance(item, dict) and (item.get("source") in entity_ids or item.get("target") in entity_ids)
    ]

    entities = [GraphEntity(**item) for item in filtered]
    rel_models = [GraphRelationship(**item) for item in relationships]
    evidence = sorted({e for ent in entities for e in (ent.evidence or [])})
    source_refs = sorted({s for ent in entities for s in (ent.source_refs or [])})
    confidence = 0.0
    if entities:
        confidence = sum(e.confidence for e in entities) / len(entities)
    provenance = graph.get("provenance", {}) if isinstance(graph, dict) else {}
    context = f"Retrieved {len(entities)} entities and {len(rel_models)} relationships from stored graph."
    return RetrieveResult(
        entities=entities,
        relationships=rel_models,
        context=context,
        evidence=evidence,
        source_refs=source_refs,
        confidence=confidence,
        provider=provenance.get("provider", "stored"),
        mode=provenance.get("mode", "stored"),
    )


def retrieve_entities(db: Session, org_id: str, payload: RetrieveRequest) -> RetrieveResult:
    client = GraphifyClient()

    if payload.business_id:
        from packages.platform.models import Business
        exists = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == org_id).first()
        if not exists:
            raise ValueError("business not found for org")

    request_data = {
        "business_id": payload.business_id,
        "org_id": org_id,
        "query": payload.query,
        "limit": payload.limit,
        "entity_types": payload.entity_types,
    }

    db_result = _db_fallback(db, org_id, payload)

    if client.is_configured():
        try:
            raw = client.retrieve(request_data)
            if not isinstance(raw, dict):
                raise ValueError("graphify retrieve response must be a JSON object")
            # If real/mcp returns entities, validate them.
            raw_entities = raw.get("entities", [])
            raw_relationships = raw.get("relationships", [])
            if raw_entities or raw_relationships:
                entities, relationships = _validate_items(raw_entities, raw_relationships)
                entities = entities[: payload.limit]
                evidence = raw.get("evidence")
                if not isinstance(evidence, list):
                    evidence = sorted({e for ent in entities for e in (ent.evidence or [])})
                source_refs = raw.get("source_refs")
                if not isinstance(source_refs, list):
                    source_refs = sorted({s for ent in entities for s in (ent.source_refs or [])})
                confidence = raw.get("confidence")
                if not isinstance(confidence, (int, float)):
                    confidence = (sum(e.confidence for e in entities) / len(entities)) if entities else db_result.confidence
                context = raw.get("context", db_result.context)
                return RetrieveResult(
                    entities=entities if entities else db_result.entities,
                    relationships=relationships if relationships else db_result.relationships,
                    context=str(context),
                    evidence=[str(x) for x in evidence] if evidence else db_result.evidence,
                    source_refs=[str(x) for x in source_refs] if source_refs else db_result.source_refs,
                    confidence=float(confidence),
                    provider=str(raw.get("provider", "graphify")),
                    mode=str(raw.get("mode", client.mode)),
                )
            # MCP/context-only result: merge context with stored entities.
            extra_context = str(raw.get("context", "")).strip()
            merged_context = db_result.context
            if extra_context:
                merged_context = merged_context + " Graphify context: " + extra_context
            return RetrieveResult(
                entities=db_result.entities,
                relationships=db_result.relationships,
                context=merged_context,
                evidence=db_result.evidence,
                source_refs=db_result.source_refs,
                confidence=db_result.confidence,
                provider=str(raw.get("provider", "graphify-mcp")),
                mode=str(raw.get("mode", client.mode)),
            )
        except Exception as exc:  # noqa: BLE001
            result = db_result
            result.context = result.context + f" (provider failed: {exc})"
            return result

    return db_result