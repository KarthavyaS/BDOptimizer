from typing import Any


def write_graph(
    uri: str,
    username: str,
    password: str,
    database: str,
    entities: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
) -> dict:
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise RuntimeError("Neo4j support is optional; install the 'neo4j' extra") from exc

    driver = GraphDatabase.driver(uri, auth=(username, password))
    try:
        with driver.session(database=database) as session:
            for entity in entities:
                session.run(
                    "MERGE (n:BusinessEntity {id: $id}) "
                    "SET n += $attributes, n.type = $type, n.name = $name",
                    id=str(entity.get("id", "")),
                    type=str(entity.get("type", "")),
                    name=str(entity.get("name", "")),
                    attributes=entity.get("attributes", {}) or {},
                )
            for relationship in relationships:
                session.run(
                    "MATCH (a:BusinessEntity {id: $source}), (b:BusinessEntity {id: $target}) "
                    "MERGE (a)-[r:RELATIONSHIP {type: $type}]->(b)",
                    source=str(relationship.get("source", "")),
                    target=str(relationship.get("target", "")),
                    type=str(relationship.get("type", "")),
                )
        return {
            "status": "completed",
            "entity_count": len(entities),
            "relationship_count": len(relationships),
        }
    finally:
        driver.close()
