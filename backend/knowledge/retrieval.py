"""Scoped retrieval compatibility facade for internal callers."""

from services.semantic_search_service import SemanticSearchService


class KnowledgeRetrievalService:
    def __init__(self, neo4j=None, chroma=None, embeddings=None):
        self.neo4j = neo4j
        self.search_service = SemanticSearchService(chroma, embeddings)

    def retrieve_context(self, query, *, db, user, top_k=5):
        from services.source_access import authorized_github_scopes, still_authorized
        from graph.neo4j_service import Neo4jService

        scopes = authorized_github_scopes(db, user)
        if not scopes:
            return {"query": query, "vector_results": [], "graph_results": []}
        alternatives = [{"$and": [{"projection_id": scope.projection},
                                   {"organization_id": scope.identity.tenant},
                                   {"connector_id": scope.identity.connector_id},
                                   {"source_instance": scope.identity.source_instance},
                                   {"repository_key": scope.identity.resource("repository")},
                                   {"source": "github"},
                                   {"identity_schema": "github-source-v1"},
                                   {"resource_key": {"$in": list(scope.resources)}}]}
                        for scope in scopes]
        where = alternatives[0] if len(alternatives) == 1 else {"$or": alternatives}
        vectors = self.search_service.search(query, top_k, where=where)["results"]
        graph = self.neo4j or Neo4jService(connection_timeout=2.0)
        try:
            relationships = graph.get_github_relationships(scopes, query.split(), top_k)
        finally:
            if self.neo4j is None:
                graph.close()
        if not still_authorized(db, user, scopes):
            return {"query": query, "vector_results": [], "graph_results": []}
        return {"query": query, "vector_results": vectors, "graph_results": relationships}

    def close(self):
        if self.neo4j is not None:
            self.neo4j.close()
