from .neo4j_service import Neo4jService
from knowledge.normalizers import normalize_github_data
from knowledge.source_identity import SourceIdentity


class GitHubNeo4jIngestion:
    def __init__(self, neo4j: Neo4jService):
        self.neo4j = neo4j

    def ingest(self, data: dict, identity: SourceIdentity, projection: str) -> int:
        records = normalize_github_data(data, identity, projection)
        self.neo4j.write_github_projection(records)
        return len(records["entities"])
