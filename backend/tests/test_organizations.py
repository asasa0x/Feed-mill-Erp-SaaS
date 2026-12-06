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
