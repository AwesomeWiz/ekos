from neo4j import GraphDatabase, Query
from config.settings import settings
from knowledge.source_identity import storage_id


class Neo4jService:
    def __init__(
        self,
        uri: str | None = None,
        username: str | None = None,
        password: str | None = None,
        connection_timeout: float | None = None,
    ):
        self.uri = settings.NEO4J_URI if uri is None else uri
        self.username = settings.NEO4J_USERNAME if username is None else username
        self.password = settings.NEO4J_PASSWORD if password is None else password

        options = {} if connection_timeout is None else {
            "connection_timeout": connection_timeout,
            "connection_acquisition_timeout": max(5.0, connection_timeout * 2),
        }
        self.driver = GraphDatabase.driver(
            self.uri,
            auth=(self.username, self.password),
            **options,
        )

    def verify_connection(self) -> bool:
        self.driver.verify_connectivity()
        return True

    def create_user(self, user_id: str, name: str, email: str | None = None) -> None:
        query = """
        MERGE (u:User {id: $user_id})
        SET u.name = $name,
            u.email = $email
        """

        with self.driver.session() as session:
            session.run(
                query,
                user_id=user_id,
                name=name,
                email=email,
            )

    def create_repository(
        self,
        repository_id: str,
        name: str,
        url: str | None = None,
    ) -> None:
        query = """
        MERGE (r:Repository {id: $repository_id})
        SET r.name = $name,
            r.url = $url
        """

        with self.driver.session() as session:
            session.run(
                query,
                repository_id=repository_id,
                name=name,
                url=url,
            )

    def create_commit(
        self,
        commit_id: str,
        message: str,
        author_id: str,
        repository_id: str,
    ) -> None:
        query = """
        MERGE (c:Commit {id: $commit_id})
        SET c.message = $message

        WITH c

        MATCH (u:User {id: $author_id})
        MATCH (r:Repository {id: $repository_id})

        MERGE (u)-[:COMMITTED]->(c)
        MERGE (c)-[:BELONGS_TO]->(r)
        """

        with self.driver.session() as session:
            session.run(
                query,
                commit_id=commit_id,
                message=message,
                author_id=author_id,
                repository_id=repository_id,
            )

    def create_issue(
        self,
        issue_id: str,
        title: str,
        repository_id: str,
        state: str | None = None,
    ) -> None:
        query = """
        MERGE (i:Issue {id: $issue_id})
        SET i.title = $title,
            i.state = $state

        WITH i

        MATCH (r:Repository {id: $repository_id})

        MERGE (i)-[:BELONGS_TO]->(r)
        """

        with self.driver.session() as session:
            session.run(
                query,
                issue_id=issue_id,
                title=title,
                repository_id=repository_id,
                state=state,
            )

    def create_pull_request(
        self,
        pull_request_id: str,
        title: str,
        repository_id: str,
        state: str | None = None,
    ) -> None:
        query = """
        MERGE (p:PullRequest {id: $pull_request_id})
        SET p.title = $title,
            p.state = $state

        WITH p

        MATCH (r:Repository {id: $repository_id})

        MERGE (p)-[:BELONGS_TO]->(r)
        """

        with self.driver.session() as session:
            session.run(
                query,
                pull_request_id=pull_request_id,
                title=title,
                repository_id=repository_id,
                state=state,
            )

    def create_document(
        self,
        document_id: str,
        title: str,
        content: str,
    ) -> None:
        query = """
        MERGE (d:Document {id: $document_id})
        SET d.title = $title,
            d.content = $content
        """

        with self.driver.session() as session:
            session.run(
                query,
                document_id=document_id,
                title=title,
                content=content,
            )

    def write_github_projection(self, records):
        """Write a versioned graph atomically, leaving legacy nodes untouched."""
        nodes = [dict(id=n.id, **n.properties) for n in records["entities"]]
        edges = [dict(source=e.source_id, target=e.target_id,
                      properties={**e.properties, "id": storage_id(e.properties["projection_id"], e.properties["resource_key"])})
                 for e in records["relationships"]]

        def write(tx):
            node_result = tx.run("""
                UNWIND $nodes AS row
                MERGE (n:CanonicalSourceEntity {id: row.id})
                SET n = row
                RETURN count(n) AS written
                """, nodes=nodes).single()
            if node_result["written"] != len(nodes):
                raise ValueError("Incomplete graph entity projection")
            result = tx.run("""
                UNWIND $edges AS row
                MATCH (s:CanonicalSourceEntity {id: row.source})
                MATCH (t:CanonicalSourceEntity {id: row.target})
                WHERE s.projection_id = row.properties.projection_id
                  AND t.projection_id = row.properties.projection_id
                  AND s.organization_id = row.properties.organization_id
                  AND t.organization_id = row.properties.organization_id
                  AND s.source_instance = row.properties.source_instance
                  AND t.source_instance = row.properties.source_instance
                MERGE (s)-[e:CANONICAL_RELATION {id: row.properties.id}]->(t)
                SET e = row.properties
                RETURN count(e) AS written
                """, edges=edges).single()
            if result["written"] != len(edges):
                raise ValueError("Incomplete graph projection")

        with self.driver.session() as session:
            session.run("CREATE CONSTRAINT canonical_source_entity_id IF NOT EXISTS "
                        "FOR (n:CanonicalSourceEntity) REQUIRE n.id IS UNIQUE").consume()
            session.run("CREATE CONSTRAINT canonical_source_relationship_id IF NOT EXISTS "
                        "FOR ()-[e:CANONICAL_RELATION]-() REQUIRE e.id IS UNIQUE").consume()
            session.execute_write(write)

    def _github_edges(self, scopes, limit, *, contributors=False, terms=(), resource_keys=None, timeout=5.0):
        from services.source_access import ReadScope, now_us

        if not scopes:
            return []
        if any(not isinstance(scope, ReadScope) for scope in scopes):
            raise ValueError("Certified source scopes required")
        parameters = [scope.parameters() for scope in scopes if scope.expires_us > now_us()]
        if not parameters:
            return []
        # Authorize the relationship itself AND both endpoint resources against the same
        # tenant, connector, repository, and immutable projection before projecting labels.
        query = """
        UNWIND $scopes AS scope
        MATCH (s:CanonicalSourceEntity)-[e:CANONICAL_RELATION]->(t:CanonicalSourceEntity)
        WHERE all(item IN [s, e, t] WHERE
              item.identity_schema = scope.identity_schema
              AND item.organization_id = scope.organization_id
              AND item.connector_id = scope.connector_id
              AND item.source_instance = scope.source_instance
              AND item.repository_key = scope.repository_key
              AND item.projection_id = scope.projection_id
              AND item.resource_key IN scope.resources)
          AND (NOT $contributors OR e.kind = 'COMMITTED')
        """
        extra = {}
        if resource_keys is not None:
            if contributors or not resource_keys or len(resource_keys) > 6:
                raise ValueError("Bounded relationship evidence keys required")
            query += " AND e.resource_key IN $resource_keys\n"
            extra["resource_keys"] = list(resource_keys)
        if contributors:
            query += """
            WITH s.resource_key AS source_id, s.label AS source_label, min(t.label) AS target_label
            RETURN source_id, source_label, target_label
            ORDER BY source_id LIMIT $limit
            """
        else:
            query += """
        WITH DISTINCT s, e, t,
             CASE WHEN any(term IN $terms WHERE toLower(s.label) CONTAINS term
                    OR toLower(t.label) CONTAINS term OR toLower(s.description) CONTAINS term
                    OR toLower(t.description) CONTAINS term) THEN 1 ELSE 0 END AS relevance
        RETURN DISTINCT s.resource_key AS source_id, s.label AS source_label, s.kind AS source_kind,
               s.description AS source_description, t.resource_key AS target_id, t.label AS target_label,
               t.kind AS target_kind, t.description AS target_description, e.kind AS relationship, relevance
            """
            if resource_keys is not None:
                query += ", e.resource_key AS relationship_id, e.projection_id AS projection_id, e.source_instance AS source_instance\n"
            query += """
        ORDER BY relevance DESC, relationship, source_id, target_id
        LIMIT $limit
            """
        with self.driver.session(default_access_mode="READ") as session:
            return [record.data() for record in session.run(Query(query, timeout=min(5.0, timeout)),
                    scopes=parameters, terms=[term.lower() for term in terms[:8]],
                    contributors=contributors, limit=max(1, min(limit, 6)), **extra)]

    def get_github_evidence(self, scope, resource_keys, *, timeout):
        """Read bounded native relationship witnesses under the existing canonical scope filter."""
        if timeout <= 0 or any(not isinstance(key, str) or key not in scope.resources for key in resource_keys):
            raise ValueError("Authorized relationship keys and positive timeout required")
        return self._github_edges((scope,), len(resource_keys), resource_keys=resource_keys, timeout=timeout)

    def get_github_relationships(self, scopes, terms, limit=6):
        # Terms are a presentation ranking hint. Authorization is always evaluated first.
        rows = self._github_edges(scopes, limit, terms=terms)
        return [{"source": row["source_label"], "relationship": row["relationship"],
                 "target": row["target_label"]} for row in rows]

    def get_github_contributors(self, scopes, limit=6):
        rows = self._github_edges(scopes, limit, contributors=True)
        return [{"source": row["source_label"], "relationship": "COMMITTED", "target": row["target_label"]}
                for row in rows]

    def get_github_graph(self, scopes, limit=6):
        kinds = {"repository": "Repository", "commit": "Commit", "account": "User",
                 "issue": "Issue", "pull_request": "PullRequest"}
        nodes, edges = {}, {}
        for row in self._github_edges(scopes, limit):
            for endpoint in ("source", "target"):
                key = row[f"{endpoint}_id"]
                kind = row[f"{endpoint}_kind"]
                nodes[key] = {"id": key, "label": row[f"{endpoint}_label"], "type": kinds[kind],
                              "description": row[f"{endpoint}_description"] or ""}
            key = (row["source_id"], row["target_id"], row["relationship"])
            edges[key] = {"source": row["source_id"], "target": row["target_id"], "relationship": row["relationship"]}
        return {"nodes": list(nodes.values()), "edges": list(edges.values())}

    def close(self) -> None:
        self.driver.close()
