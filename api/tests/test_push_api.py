from sqlalchemy import select

from whypoint.models import PushSubscription

EP = "https://push.example/abc"


def _body(endpoint=EP, p256dh="k1", auth="a1"):
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def _rows(session):
    session.expire_all()
    return session.scalars(select(PushSubscription)).all()


def test_subscribe_creates_row(client, auth_as, session, user_id):
    auth_as(user_id)
    r = client.post("/push/subscriptions", json=_body())
    assert r.status_code == 204
    (row,) = _rows(session)
    assert (row.user_id, row.endpoint, row.p256dh, row.auth) == (user_id, EP, "k1", "a1")


def test_resubscribe_same_endpoint_updates_keys_and_owner(
    client, auth_as, session, user_id, other_user_id
):
    auth_as(other_user_id)
    client.post("/push/subscriptions", json=_body())
    auth_as(user_id)
    assert client.post("/push/subscriptions", json=_body(p256dh="k2", auth="a2")).status_code == 204
    (row,) = _rows(session)
    assert (row.user_id, row.p256dh, row.auth) == (user_id, "k2", "a2")


def test_unsubscribe_own(client, auth_as, session, user_id):
    auth_as(user_id)
    client.post("/push/subscriptions", json=_body())
    r = client.request("DELETE", "/push/subscriptions", json={"endpoint": EP})
    assert r.status_code == 204
    assert _rows(session) == []


def test_unsubscribe_other_users_endpoint_keeps_row(
    client, auth_as, session, user_id, other_user_id
):
    auth_as(other_user_id)
    client.post("/push/subscriptions", json=_body())
    auth_as(user_id)
    r = client.request("DELETE", "/push/subscriptions", json={"endpoint": EP})
    assert r.status_code == 204
    (row,) = _rows(session)
    assert row.user_id == other_user_id


def test_unauthenticated_401(client):
    assert client.post("/push/subscriptions", json=_body()).status_code == 401


def test_missing_keys_422(client, auth_as, user_id):
    auth_as(user_id)
    assert client.post("/push/subscriptions", json={"endpoint": EP}).status_code == 422


def test_endpoint_must_be_https_and_bounded(client, auth_as, user_id):
    auth_as(user_id)
    for bad in ("http://push.example/a", "javascript:x", "https://" + "a" * 2048):
        assert client.post("/push/subscriptions", json=_body(endpoint=bad)).status_code == 422
        r = client.request("DELETE", "/push/subscriptions", json={"endpoint": bad})
        assert r.status_code == 422
