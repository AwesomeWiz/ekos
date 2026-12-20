from unittest.mock import Mock, patch
import pytest

from graph.neo4j_service import Neo4jService
from services.graph_context_service import retrieve_graph_context, permitted_github_repositories


RESULTS = [{"metadata": {"source": "github", "repository": "AwesomeWiz/ekos"}}]
EDGES = [{"source": "contributor", "relationship": "COMMITTED", "target": "abc123"},
         {"source": "abc123", "relationship": "BELONGS_TO", "target": "ekos"}]


def test_connection_defaults_use_central_settings():
    with patch("graph.neo4j_service.settings") as config, patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        config.NEO4J_URI = "bolt://configured-host:7687"
        config.NEO4J_USERNAME = "configured-user"
        config.NEO4J_PASSWORD = "configured-password"
        service = Neo4jService()
        assert service.uri == config.NEO4J_URI
        assert service.username == config.NEO4J_USERNAME
        driver.assert_called_once_with(config.NEO4J_URI, auth=(config.NEO4J_USERNAME, config.NEO4J_PASSWORD))


def test_explicit_connection_overrides_and_timeout_are_preserved():
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        service = Neo4jService(uri="bolt://test-host:7687", username="test-user", password="test-password", connection_timeout=2)
        assert service.uri == "bolt://test-host:7687"
        assert service.username == "test-user"
        driver.assert_called_once_with("bolt://test-host:7687", auth=("test-user", "test-password"),
                                       connection_timeout=2, connection_acquisition_timeout=5.0)


def test_partial_overrides_keep_settings_for_unspecified_values():
    with patch("graph.neo4j_service.settings") as config, patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        config.NEO4J_URI = "bolt://configured-host:7687"
        config.NEO4J_USERNAME = "configured-user"
        config.NEO4J_PASSWORD = "configured-password"
        Neo4jService(username="override-user", password="")
        driver.assert_called_once_with(config.NEO4J_URI, auth=("override-user", ""))


def driver_scope():
    from knowledge.source_identity import SourceIdentity
    from services.source_access import ReadScope, now_us
    identity = SourceIdentity("org", "connector", "100", "AwesomeWiz/ekos")
    return ReadScope(identity, "revision", "publication", "grant",
                     (identity.resource("repository"),), now_us() + 60_000_000)


def test_existing_driver_executes_a_bounded_parameterized_read_only_query():
    scope = driver_scope()
    row = {"source_label": "contributor", "relationship": "COMMITTED", "target_label": "abc123"}
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        service = Neo4jService()
        session = driver.return_value.session.return_value.__enter__.return_value
        session.run.return_value = [Mock(data=Mock(return_value=row))]
        assert service.get_github_relationships([scope], ["contributor"], limit=6) == EDGES[:1]
        driver.return_value.session.assert_called_once_with(default_access_mode="READ")
        query = session.run.call_args.args[0]
        assert "CANONICAL_RELATION" in query.text
        assert "MERGE" not in query.text and "CREATE" not in query.text
        assert query.timeout == 5.0
        assert session.run.call_args.kwargs["scopes"] == [scope.parameters()]
        assert session.run.call_args.kwargs["limit"] == 6
        service.close()
        driver.return_value.close.assert_called_once()


def test_empty_repository_scope_does_not_query_graph():
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        assert Neo4jService().get_github_relationships([], []) == []
        driver.return_value.session.assert_not_called()


def test_context_uses_only_permitted_repository_ids_and_closes_connection():
    scope = driver_scope()
    with patch("services.graph_context_service.Neo4jService") as service:
        service.return_value.get_github_contributors.return_value = EDGES
        result = retrieve_graph_context("Who contributed to ekos?", RESULTS, scopes=(scope,), contributor=True)
    assert result == EDGES
    assert service.call_args.kwargs["connection_timeout"] == 2.0
    service.return_value.get_github_contributors.assert_called_once_with((scope,), limit=6)
    service.return_value.close.assert_called_once()


def test_graph_errors_are_optional_and_close_the_driver():
    with patch("services.graph_context_service.Neo4jService") as service:
        service.return_value.get_github_contributors.side_effect = RuntimeError("graph offline")
        assert retrieve_graph_context("Contributors?", RESULTS, scopes=(driver_scope(),), contributor=True) == []
        service.return_value.close.assert_called_once()


def test_no_graph_matches_returns_empty_context():
    with patch("services.graph_context_service.Neo4jService") as service:
        service.return_value.get_github_contributors.return_value = []
        assert retrieve_graph_context("Contributors?", RESULTS, scopes=(driver_scope(),), contributor=True) == []


def test_unscoped_or_invalid_repository_names_never_open_neo4j():
    with patch("services.graph_context_service.Neo4jService") as service:
        assert retrieve_graph_context("Contributors?", []) == []
        assert retrieve_graph_context("Contributors?", RESULTS) == []
        service.assert_not_called()


@pytest.mark.parametrize("source", ["jira", "confluence", "slack"])
def test_normalized_graph_context_requires_authorized_endpoints(source):
    results = [{"metadata": {"source": source, "organization_id": "org", "connector_id": "connector",
                             "knowledge_entity_id": f"{source}:org:connector:Issue:1"}}]
    with patch("services.graph_context_service.Neo4jService") as service:
        assert retrieve_graph_context("Related knowledge?", results) == []
        service.assert_not_called()


def test_normalized_graph_context_rejects_foreign_entity_ids():
    results = [{"metadata": {"source": "github", "connector_id": "other", "projection_id": "revision"}}]
    with patch("services.graph_context_service.Neo4jService") as service:
        assert retrieve_graph_context("Related knowledge?", results, scopes=(driver_scope(),)) == []
        service.assert_not_called()


def test_contributor_query_groups_by_person_before_limit():
    row = {"source_label": "contributor", "target_label": "abc123"}
    with patch("graph.neo4j_service.GraphDatabase.driver") as driver:
        session = driver.return_value.session.return_value.__enter__.return_value
        session.run.return_value = [Mock(data=Mock(return_value=row))]
        service = Neo4jService()
        assert service.get_github_contributors([driver_scope()], limit=100) == EDGES[:1]
        query = session.run.call_args.args[0]
        assert "min(t.label)" in query.text and "e.kind = 'COMMITTED'" in query.text
        assert "all(item IN [s, e, t]" in query.text
        assert session.run.call_args.kwargs["limit"] == 6


def test_unknown_repository_does_not_broaden_scope(db):
    from tests.source_fixtures import add_connector, enroll
    from models.user import User
    user = db.query(User).filter(User.email == "arnold@aekos.com").one()
    scope = enroll(db, user, add_connector(db, user.organization_id, "team/ekos"))
    assert permitted_github_repositories(db, user, "Who contributed to the ekos repository?") == (scope,)
    assert permitted_github_repositories(db, user, "Who contributed to the secret repository?") == ()
