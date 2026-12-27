import base64
import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.models import (
    AccessToken,
    Cart,
    CheckoutConfirmation,
    Group,
    Order,
    User,
)


def signup(client, email: str, password: str = "correct-horse-battery") -> dict:
    response = client.post(
        "/auth/signup",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201
    return response.json()


def login(client, email: str, password: str = "correct-horse-battery") -> str:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_signup_and_login_store_only_password_and_token_hashes(
    client,
    db_session: Session,
) -> None:
    password = "correct-horse-battery"
    signup(client, "alice@example.test", password)
    token = login(client, "alice@example.test", password)
    decoded_token = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))

    user = db_session.scalar(select(User).where(User.email == "alice@example.test"))
    stored_token = db_session.scalar(select(AccessToken))
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert user.password_hash != password
    assert stored_token is not None
    assert len(decoded_token) == 32
    assert stored_token.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert stored_token.token_hash != token
    assert "token" not in AccessToken.__table__.columns


def test_wrong_password_does_not_issue_a_token(client, db_session: Session) -> None:
    signup(client, "alice@example.test")

    response = client.post(
        "/auth/login",
        json={"email": "alice@example.test", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert db_session.scalar(select(AccessToken)) is None


def test_logout_revokes_only_the_presented_token(client, db_session: Session) -> None:
    signup(client, "logout@example.test")
    first_token = login(client, "logout@example.test")
    second_token = login(client, "logout@example.test")

    response = client.post("/auth/logout", headers=bearer(first_token))

    assert response.status_code == 204
    assert client.get("/auth/profile", headers=bearer(first_token)).status_code == 401
    assert client.get("/auth/profile", headers=bearer(second_token)).status_code == 200
    assert db_session.query(AccessToken).count() == 1


@pytest.mark.parametrize(
    "authorization",
    [None, "Basic abc", "Bearer malformed", f"Bearer {'x' * 43}"],
)
def test_missing_malformed_and_unknown_tokens_are_unauthorized(
    client,
    authorization: str | None,
) -> None:
    headers = {} if authorization is None else {"Authorization": authorization}

    response = client.get("/auth/profile", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_user_cannot_read_another_users_owned_resources(
    client,
    db_session: Session,
) -> None:
    user_a = signup(client, "alice@example.test")
    user_b = signup(client, "bob@example.test")
    token_a = login(client, "alice@example.test")
    token_b = login(client, "bob@example.test")
    profile_b = client.patch(
        "/auth/profile",
        headers=bearer(token_b),
        json={
            "diet": "jain",
            "allergens": ["peanut"],
            "budget": 1000,
            "address": "Bob's address",
        },
    )
    assert profile_b.status_code == 200

    cart = Cart(user_id=user_a["id"], items=[{"dish_id": "D0001"}])
    order = Order(user_id=user_a["id"], status="pending", details={"total": 100})
    group = Group(user_id=user_a["id"], name="Alice's group")
    db_session.add_all([cart, order, group])
    db_session.flush()
    now = datetime.now(timezone.utc)
    confirmation = CheckoutConfirmation(
        user_id=user_a["id"],
        cart_id=cart.id,
        order_id=order.id,
        token_hash="a" * 64,
        snapshot_hash="b" * 64,
        total=100,
        eta_minutes=10,
        eta_lat=12.97,
        eta_lng=77.59,
        expires_at=now + timedelta(minutes=10),
        used_at=now,
        legacy_confirmation_id=42,
    )
    db_session.add(confirmation)
    db_session.commit()

    assert client.get(f"/cart/{cart.id}", headers=bearer(token_a)).status_code == 200
    assert client.get(f"/orders/{order.id}", headers=bearer(token_a)).status_code == 200
    own_confirmation = client.get(
        f"/orders/{order.id}/confirmation",
        headers=bearer(token_a),
    )
    assert own_confirmation.status_code == 200
    assert own_confirmation.json()["id"] == 42
    assert own_confirmation.json()["confirmed"] is True
    assert client.get(f"/groups/{group.id}", headers=bearer(token_a)).status_code == 200

    assert client.get(f"/cart/{cart.id}", headers=bearer(token_b)).status_code == 404
    assert client.get(f"/orders/{order.id}", headers=bearer(token_b)).status_code == 404
    assert client.get(
        f"/orders/{order.id}/confirmation",
        headers=bearer(token_b),
    ).status_code == 404
    assert client.get(f"/groups/{group.id}", headers=bearer(token_b)).status_code == 404
    assert client.get(
        f"/auth/profile/{user_a['id']}",
        headers=bearer(token_b),
    ).status_code == 404

    response = client.get("/auth/profile", headers=bearer(token_b))
    assert response.status_code == 200
    assert response.json()["id"] == user_b["id"]
    assert response.json()["address"] == "Bob's address"


def test_profile_validates_diet_allergens_and_positive_budget(client) -> None:
    signup(client, "alice@example.test")
    token = login(client, "alice@example.test")
    headers = bearer(token)

    assert client.patch("/auth/profile", headers=headers, json={"diet": "vegan"}).status_code == 422
    assert client.patch(
        "/auth/profile",
        headers=headers,
        json={"allergens": ["not-in-dataset"]},
    ).status_code == 422
    assert client.patch("/auth/profile", headers=headers, json={"budget": 0}).status_code == 422
    assert client.patch("/auth/profile", headers=headers, json={"budget": True}).status_code == 422

    response = client.patch(
        "/auth/profile",
        headers=headers,
        json={"diet": "eggetarian", "allergens": ["dairy", "tree_nut"], "budget": 2500},
    )
    assert response.status_code == 200
    assert response.json()["diet"] == "eggetarian"
    assert response.json()["allergens"] == ["dairy", "tree_nut"]
    assert response.json()["budget"] == 2500


def test_login_is_rate_limited_per_ip(client) -> None:
    payload = {"email": "unknown@example.test", "password": "wrong-password"}

    for _ in range(10):
        response = client.post("/auth/login", json=payload)
        assert response.status_code == 401

    response = client.post("/auth/login", json=payload)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0
