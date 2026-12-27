from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.models import UserAddress


def _account(client, email: str) -> str:
    password = "correct-horse-battery"
    assert client.post(
        "/auth/signup",
        json={"email": email, "password": password},
    ).status_code == 201
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_saved_addresses_have_one_default_synced_to_profile(
    client,
    db_session: Session,
) -> None:
    token = _account(client, f"addresses-{uuid4().hex}@example.test")
    headers = _headers(token)

    first = client.post(
        "/auth/addresses",
        headers=headers,
        json={"label": "Home", "address": "12 Lake Road"},
    )
    assert first.status_code == 201
    first_address = first.json()
    assert first_address["is_default"] is True

    second = client.post(
        "/auth/addresses",
        headers=headers,
        json={"label": "Office", "address": "9 Market Street"},
    )
    assert second.status_code == 201
    second_address = second.json()
    assert second_address["is_default"] is False
    assert client.get("/auth/profile", headers=headers).json()["address"] == "12 Lake Road"

    selected = client.post(
        f"/auth/addresses/{second_address['id']}/default",
        headers=headers,
    )
    assert selected.status_code == 200
    assert selected.json()["is_default"] is True
    assert client.get("/auth/profile", headers=headers).json()["address"] == "9 Market Street"

    deleted = client.delete(
        f"/auth/addresses/{second_address['id']}",
        headers=headers,
    )
    assert deleted.status_code == 204
    remaining = client.get("/auth/addresses", headers=headers)
    assert remaining.status_code == 200
    assert [row["id"] for row in remaining.json()] == [first_address["id"]]
    assert remaining.json()[0]["is_default"] is True
    assert client.get("/auth/profile", headers=headers).json()["address"] == "12 Lake Road"
    assert db_session.scalar(
        select(UserAddress).where(UserAddress.id == first_address["id"])
    ).address == "12 Lake Road"


def test_profile_address_updates_default_and_addresses_are_user_owned(client) -> None:
    token_a = _account(client, f"addresses-a-{uuid4().hex}@example.test")
    token_b = _account(client, f"addresses-b-{uuid4().hex}@example.test")
    headers_a = _headers(token_a)
    headers_b = _headers(token_b)

    saved = client.post(
        "/auth/addresses",
        headers=headers_a,
        json={"label": "Home", "address": "Old address"},
    ).json()
    updated = client.patch(
        "/auth/profile",
        headers=headers_a,
        json={"address": "Updated address"},
    )
    assert updated.status_code == 200
    assert updated.json()["address"] == "Updated address"
    assert client.get("/auth/addresses", headers=headers_a).json()[0]["address"] == "Updated address"

    assert client.post(
        f"/auth/addresses/{saved['id']}/default",
        headers=headers_b,
    ).status_code == 404
    assert client.delete(
        f"/auth/addresses/{saved['id']}",
        headers=headers_b,
    ).status_code == 404
