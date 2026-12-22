"""Bearer token auth keeps the Android/WebView client working cross-origin."""
from __future__ import annotations

from fastapi.testclient import TestClient

from server import app


client = TestClient(app)


def _obtain_token() -> str:
    candidates = [
        ("testuser", "test-password-123"),
        ("bearer-owner", "bearer-test-password-123"),
    ]
    if client.get("/api/auth/status").json()["setupRequired"]:
        response = client.post("/api/auth/setup", json={"username": candidates[0][0], "password": candidates[0][1]})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["authenticated"] is True and body.get("token")
        return body["token"]

    last_response = None
    for username, password in candidates:
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        if response.status_code == 200:
            body = response.json()
            assert body["authenticated"] is True and body.get("token")
            return body["token"]
        last_response = response
    raise AssertionError(last_response.text if last_response else "no token")


def test_bearer_token_grants_access_without_cookie():
    token = _obtain_token()
    headers = {"Authorization": f"Bearer {token}"}
    anonymous = TestClient(app)

    assert anonymous.get("/api/paper/portfolios").status_code == 401
    assert anonymous.get("/api/auth/status").json()["authenticated"] is False

    status = anonymous.get("/api/auth/status", headers=headers)
    assert status.status_code == 200
    assert status.json()["authenticated"] is True

    portfolios = anonymous.get("/api/paper/portfolios", headers=headers)
    assert portfolios.status_code == 200

    health = anonymous.get("/api/health", headers=headers).json()
    assert health["authenticated"] is True


def test_cors_preflight_allows_bearer_from_tauri_origin():
    for method, path in (("GET", "/api/paper/portfolios"), ("DELETE", "/api/paper/portfolios/1/orders/1")):
        response = client.options(
            path,
            headers={
                "Origin": "http://tauri.localhost",
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert response.status_code == 200, response.text
        assert response.headers.get("access-control-allow-origin") in ("*", "http://tauri.localhost")
        assert "authorization" in response.headers.get("access-control-allow-headers", "").lower()


def test_bearer_logout_revokes_token():
    token = _obtain_token()
    headers = {"Authorization": f"Bearer {token}"}
    anonymous = TestClient(app)

    assert anonymous.get("/api/paper/portfolios", headers=headers).status_code == 200
    assert anonymous.post("/api/auth/logout", headers=headers).status_code == 200
    assert anonymous.get("/api/paper/portfolios", headers=headers).status_code == 401
