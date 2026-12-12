from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_organization_registration_profile_and_cross_org_rejection(client):
    org_a = register_org(
        client,
        org_name="Indus Feeds Corp",
        owner_email="owner@indus-org.feedmill.com",
    )
    org_b = register_org(
        client,
        org_name="Chenab Feeds Corp",
        owner_email="owner@chenab-org.feedmill.com",
    )

    token_a = org_a["access_token"]
    org_a_id = org_a["organization"]["id"]
    org_b_id = org_b["organization"]["id"]

    # Duplicate email registration rejected
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Duplicate Mill",
            "owner_full_name": "Dup Owner",
            "owner_email": "owner@indus-org.feedmill.com",
            "owner_phone": "0300-1234567",
            "password": "ValidPassword1",
        },
    )
    assert dup.status_code == 409

    # Own organization profile accessible
    cur = client.get("/api/v1/organizations/current", headers=auth_headers(token_a))
    assert cur.status_code == 200
    data = cur.get_json()
    assert data["organization"]["id"] == org_a_id
    assert data["organization"]["status"] == "active"
    assert data["subscription"]["plan_code"] == "starter_trial"

    # Update own organization settings
    upd = client.patch(
        "/api/v1/organizations/current",
        headers=auth_headers(token_a),
        json={
            "legal_name": "Indus Feeds Private Limited",
            "tax_id": "NTN-778899",
            "settings": {"bag_standard_weight_kg": 40},
        },
    )
    assert upd.status_code == 200
    assert upd.get_json()["organization"]["tax_id"] == "NTN-778899"
    assert upd.get_json()["organization"]["settings"]["bag_standard_weight_kg"] == 40

    # Cross-organization read & write strictly rejected
    cross_read = client.get(
        f"/api/v1/organizations/{org_b_id}", headers=auth_headers(token_a)
    )
    assert cross_read.status_code == 403
    assert cross_read.get_json()["error"]["code"] == "CROSS_TENANT_FORBIDDEN"

    cross_write = client.patch(
        f"/api/v1/organizations/{org_b_id}",
        headers=auth_headers(token_a),
        json={"name": "Hijacked Name"},
    )
    assert cross_write.status_code == 403
    assert cross_write.get_json()["error"]["code"] == "CROSS_TENANT_FORBIDDEN"


import pytest

_VALID_REGISTRATION = {
    "organization_name": "Validation Feeds Ltd.",
    "owner_full_name": "Tariq Mahmood",
    "owner_email": "owner@validation-feeds.example.com",
    "owner_phone": "+92-300-1234567",
    "password": "StrongPass123",
    "country": "Pakistan",
    "currency": "PKR",
    "timezone": "Asia/Karachi",
}


@pytest.mark.parametrize(
    "override, bad_field",
    [
        ({"organization_name": ""}, "organization_name"),
        ({"organization_name": "<b>"}, "organization_name"),
        ({"organization_name": "12345"}, "organization_name"),
        ({"owner_full_name": ""}, "owner_full_name"),
        ({"owner_full_name": "Tariq123"}, "owner_full_name"),
        ({"owner_full_name": "T"}, "owner_full_name"),
        ({"owner_email": "not-an-email"}, "owner_email"),
        ({"owner_email": ""}, "owner_email"),
        ({"owner_phone": ""}, "owner_phone"),
        ({"owner_phone": "abc123"}, "owner_phone"),
        ({"owner_phone": "12345"}, "owner_phone"),
        ({"owner_phone": "+92-200-1234567"}, "owner_phone"),
        ({"password": "short1"}, "password"),
        ({"password": "onlyletters"}, "password"),
        ({"password": "12345678"}, "password"),
        ({"registration_number": "@@##"}, "registration_number"),
        ({"country": "P4k"}, "country"),
        ({"currency": "XYZ"}, "currency"),
        ({"timezone": "Mars/Base"}, "timezone"),
    ],
)
def test_registration_rejects_invalid_direct_requests(client, override, bad_field):
    body = {**_VALID_REGISTRATION, **override}
    resp = client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == 422, resp.get_json()
    assert bad_field in str(resp.get_json())


def test_registration_rejects_missing_required_and_unknown_fields(client):
    for field in ("organization_name", "owner_full_name", "owner_email", "owner_phone", "password"):
        body = {k: v for k, v in _VALID_REGISTRATION.items() if k != field}
        assert client.post("/api/v1/auth/register", json=body).status_code == 422, field
    assert client.post("/api/v1/auth/register", json={}).status_code == 422
    extra = {**_VALID_REGISTRATION, "is_platform_super_admin": True}
    assert client.post("/api/v1/auth/register", json=extra).status_code == 422


def test_registration_accepts_valid_payload_and_normalizes_phone(client):
    body = {**_VALID_REGISTRATION, "owner_phone": "0300 1234567", "legal_name": "", "registration_number": ""}
    resp = client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == 201, resp.get_json()
    assert resp.get_json()["user"]["phone"] == "+92-300-1234567"
