from main import app


def test_legacy_global_knowledge_route_is_absent(client):
    assert "/knowledge/search" not in app.openapi()["paths"]
    assert client.get("/knowledge/search", params={"query": "synthetic"}).status_code == 404


def test_legacy_router_cannot_publish_global_retrieval_if_included():
    from api.knowledge import router

    assert not router.routes
