from __future__ import annotations

from tests.conftest import auth_headers, register_org


def test_district_and_branch_lifecycle_and_invalid_org_assignment(client):
    org_a = register_org(
        client, org_name="District Mill A", owner_email="owner.da@mill.feedmill.com"
    )
    org_b = register_org(
        client, org_name="District Mill B", owner_email="owner.db@mill.feedmill.com"
    )
    tok_a = org_a["access_token"]
    tok_b = org_b["access_token"]

    # Create district A1
    d1_resp = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_a),
        json={"name": "Central Punjab", "code": "CP01", "region": "Punjab"},
    )
    assert d1_resp.status_code == 201
    dist_a1 = d1_resp.get_json()["district"]

    # Create district A2
    d2_resp = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_a),
        json={"name": "South Punjab", "code": "SP01", "region": "Punjab"},
    )
    assert d2_resp.status_code == 201
    dist_a2 = d2_resp.get_json()["district"]

    # Duplicate code in same org rejected, but SAME code in Org B is allowed!
    dup_same_org = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_a),
        json={"name": "Another Name", "code": "CP01"},
    )
    assert dup_same_org.status_code == 409

    same_code_org_b = client.post(
        "/api/v1/districts",
        headers=auth_headers(tok_b),
        json={"name": "Central Punjab", "code": "CP01"},
    )
    assert same_code_org_b.status_code == 201, f"same_code_org_b failed: {same_code_org_b.get_json()}"
    dist_b1 = same_code_org_b.get_json()["district"]

    # Update district A1
    upd = client.patch(
        f"/api/v1/districts/{dist_a1['id']}",
        headers=auth_headers(tok_a),
        json={"name": "Central Punjab Updated", "description": "Primary zone"},
    )
    assert upd.status_code == 200
    assert upd.get_json()["district"]["name"] == "Central Punjab Updated"

    # Create branch in District A1
    b1_resp = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_a),
        json={
            "district_id": dist_a1["id"],
            "name": "Lahore Mill 1",
            "code": "LHR01",
            "branch_type": "mill_branch",
        },
    )
    assert b1_resp.status_code == 201
    branch_a1 = b1_resp.get_json()["branch"]
    assert branch_a1["district_id"] == dist_a1["id"]

    # Reassign branch A1 to district A2 within same org
    reassign = client.patch(
        f"/api/v1/branches/{branch_a1['id']}",
        headers=auth_headers(tok_a),
        json={"district_id": dist_a2["id"]},
    )
    assert reassign.status_code == 200
    assert reassign.get_json()["branch"]["district_id"] == dist_a2["id"]

    # Reject creating branch in Org A assigned to Org B's district
    bad_create = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_a),
        json={
            "district_id": dist_b1["id"],
            "name": "Cross Org Illegal Branch",
            "code": "XORG1",
        },
    )
    assert bad_create.status_code == 400
    assert bad_create.get_json()["error"]["code"] == "INVALID_DISTRICT"

    # Reject reassigning branch A1 to Org B's district
    bad_reassign = client.patch(
        f"/api/v1/branches/{branch_a1['id']}",
        headers=auth_headers(tok_a),
        json={"district_id": dist_b1["id"]},
    )
    assert bad_reassign.status_code == 400
    assert bad_reassign.get_json()["error"]["code"] == "INVALID_DISTRICT"

    # Deactivate & reactivate district and branch
    deact_b = client.post(
        f"/api/v1/branches/{branch_a1['id']}/deactivate",
        headers=auth_headers(tok_a),
    )
    assert deact_b.status_code == 200
    assert deact_b.get_json()["branch"]["is_active"] is False

    act_b = client.post(
        f"/api/v1/branches/{branch_a1['id']}/activate",
        headers=auth_headers(tok_a),
    )
    assert act_b.status_code == 200
    assert act_b.get_json()["branch"]["is_active"] is True

    deact_d = client.post(
        f"/api/v1/districts/{dist_a1['id']}/deactivate",
        headers=auth_headers(tok_a),
    )
    assert deact_d.status_code == 200
    assert deact_d.get_json()["district"]["is_active"] is False

    # Cannot create branch in deactivated district
    inact_br = client.post(
        "/api/v1/branches",
        headers=auth_headers(tok_a),
        json={"district_id": dist_a1["id"], "name": "Blocked Branch", "code": "BLK1"},
    )
    assert inact_br.status_code == 400
    assert inact_br.get_json()["error"]["code"] == "DISTRICT_INACTIVE"
