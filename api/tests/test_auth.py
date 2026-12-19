import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from whypoint.core.auth import CurrentUser, get_current_user
from whypoint.core.config import Settings, get_settings

SECRET = "test-secret-that-is-at-least-32-bytes-long"


def make_app(settings: Settings, jwk_client=None) -> TestClient:
    app = FastAPI()

    @app.get("/me")
    def me(user: CurrentUser = Depends(get_current_user)):
        return {"id": user.id, "is_anonymous": user.is_anonymous}

    app.dependency_overrides[get_settings] = lambda: settings
    if jwk_client is not None:
        from whypoint.core import auth

        app.dependency_overrides[auth.get_jwk_client] = lambda: jwk_client
    return TestClient(app)


def token(secret=SECRET, sub="user-1", aud="authenticated", exp_in=300, alg="HS256", **extra):
    payload = {"sub": sub, "aud": aud, "exp": int(time.time()) + exp_in, **extra}
    return jwt.encode(payload, secret, algorithm=alg)


def bearer(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def hs_client():
    return make_app(Settings(supabase_jwt_secret=SECRET))


def test_valid_token_returns_sub(hs_client):
    response = hs_client.get("/me", headers=bearer(token(sub="abc-123")))
    assert response.status_code == 200
    assert response.json() == {"id": "abc-123", "is_anonymous": False}


def test_anonymous_claim(hs_client):
    anon = hs_client.get("/me", headers=bearer(token(is_anonymous=True))).json()
    assert anon["is_anonymous"] is True
    assert hs_client.get("/me", headers=bearer(token())).json()["is_anonymous"] is False


def test_missing_header_401(hs_client):
    assert hs_client.get("/me").status_code == 401


def test_non_bearer_header_401(hs_client):
    assert hs_client.get("/me", headers={"Authorization": token()}).status_code == 401


def test_expired_token_401(hs_client):
    assert hs_client.get("/me", headers=bearer(token(exp_in=-10))).status_code == 401


def test_wrong_signature_401(hs_client):
    wrong = token(secret="another-secret-that-is-also-32-bytes-long")
    assert hs_client.get("/me", headers=bearer(wrong)).status_code == 401


def test_wrong_audience_401(hs_client):
    assert hs_client.get("/me", headers=bearer(token(aud="someone-else"))).status_code == 401


def test_token_without_sub_401(hs_client):
    payload = {"aud": "authenticated", "exp": int(time.time()) + 300}
    no_sub = jwt.encode(payload, SECRET, algorithm="HS256")
    assert hs_client.get("/me", headers=bearer(no_sub)).status_code == 401


def test_unconfigured_auth_is_a_500_not_a_401():
    client = make_app(Settings(supabase_jwt_secret=None, supabase_jwks_url=None))
    assert client.get("/me", headers=bearer(token())).status_code == 500


def test_jwks_mode_verifies_with_the_signing_key_from_the_client():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    fake_client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=private_key.public_key())
    )
    client = make_app(
        Settings(supabase_jwks_url="https://example.test/jwks.json"), jwk_client=fake_client
    )
    good = token(secret=private_key, sub="rsa-user", alg="RS256")
    assert client.get("/me", headers=bearer(good)).json() == {
        "id": "rsa-user",
        "is_anonymous": False,
    }

    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = token(secret=other_key, alg="RS256")
    assert client.get("/me", headers=bearer(forged)).status_code == 401


def test_jwks_endpoint_outage_is_a_503_not_a_401():
    def unreachable(_token):
        raise jwt.PyJWKClientConnectionError("jwks endpoint is down")

    client = make_app(
        Settings(supabase_jwks_url="https://example.test/jwks.json"),
        jwk_client=SimpleNamespace(get_signing_key_from_jwt=unreachable),
    )
    assert client.get("/me", headers=bearer(token(alg="HS256"))).status_code == 503


def test_unknown_signing_key_id_is_a_401():
    def unknown_kid(_token):
        raise jwt.PyJWKClientError("Unable to find a signing key that matches")

    client = make_app(
        Settings(supabase_jwks_url="https://example.test/jwks.json"),
        jwk_client=SimpleNamespace(get_signing_key_from_jwt=unknown_kid),
    )
    assert client.get("/me", headers=bearer(token(alg="HS256"))).status_code == 401
