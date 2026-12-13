from main import app


def test_legacy_global_knowledge_route_is_absent(client):
    assert "/knowledge/search" not in app.openapi()["paths"]
    assert client.get("/knowledge/search", params={"query": "synthetic"}).status_code == 404


def test_legacy_router_cannot_publish_global_retrieval_if_included():
    from api.knowledge import router

    assert not router.routes


def test_retired_route_returns_the_same_empty_boundary_for_all_scopes(client):
    for headers in ({}, {"Authorization": "Bearer invalid"}, {"X-Tenant": "synthetic-other"}):
        response = client.get("/knowledge/search", params={"query": "synthetic-private"}, headers=headers)
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}
