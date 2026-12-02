from fastapi.testclient import TestClient

from whypoint.main import app


def preflight(origin: str):
    return TestClient(app).options(
        "/positions",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


def test_configured_origin_is_allowed_to_send_authorization():
    response = preflight("http://localhost:3000")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_other_origins_get_no_cors_headers():
    response = preflight("https://evil.example")
    assert "access-control-allow-origin" not in response.headers
