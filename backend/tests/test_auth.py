from auth.security import hash_password, verify_password, create_access_token, decode_access_token

def test_password_hashing_and_verification():
    password = "SecretPassword123!"
    hashed = hash_password(password)
    
    assert hashed != password
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword", hashed) is False

def test_jwt_generation_and_validation():
    payload = {"user_id": "user-uuid-123", "role": "Developer", "organization": "ABC Solutions"}
    token = create_access_token(payload)
    
    assert isinstance(token, str)
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["user_id"] == "user-uuid-123"
    assert decoded["role"] == "Developer"
    assert decoded["organization"] == "ABC Solutions"

def test_login_valid_credentials(client):
    response = client.post("/api/login", json={
        "email": "arnold@aekos.com",
        "password": "password123"
    })
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"

def test_login_invalid_credentials(client):
    response = client.post("/api/login", json={
        "email": "arnold@aekos.com",
        "password": "wrongpassword"
    })
    assert response.status_code == 401
    assert "detail" in response.json()


def test_policy_gated_retrieval_and_private_responses(client, monkeypatch):
    from config.settings import settings

    response = client.post("/api/login", json={"email": "arnold@aekos.com", "password": "password123"})
    assert response.headers["cache-control"] == "no-store"
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    monkeypatch.setattr(settings, "AEKOS_DEMO_MODE", False)
    monkeypatch.setattr(settings, "AEKOS_ENVIRONMENT", "production")
    for route, field in (("/api/search", "query"), ("/api/chat", "message")):
        result = client.post(route, headers=headers, json={field: "synthetic"})
        assert result.status_code == 503
        assert result.headers["cache-control"] == "no-store"
    for route in ("/api/graph", "/api/search/status"):
        result = client.get(route, headers=headers)
        assert result.status_code == 503
        assert result.headers["cache-control"] == "no-store"


def test_production_configuration_and_required_expiry():
    import jwt
    import pytest
    from pydantic import ValidationError
    from config.settings import Settings, settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, AEKOS_ENVIRONMENT="production", AEKOS_DEMO_MODE=True)
    assert decode_access_token(jwt.encode({"sub": "demo"}, settings.JWT_SECRET, algorithm="HS256")) is None


def test_login_validation_omits_submitted_password(client):
    value = "é" * 37
    response = client.post("/api/login", json={"email": "someone@example.org", "password": value})
    assert response.status_code == 422
    assert value not in response.text
    assert "input" not in response.json()["detail"][0]
