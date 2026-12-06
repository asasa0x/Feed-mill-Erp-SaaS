from __future__ import annotations

import hashlib
import hmac
import json

from tests.conftest import auth_headers, register_org


def _sign_sandbox_webhook(app, payload_bytes: bytes) -> str:
    secret = app.config.get("PAYMENT_WEBHOOK_SECRET") or app.config.get("JWT_SECRET_KEY")
    return "sha256=" + hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def test_billing_checkout_verification_webhooks_refunds_pdfs_and_gl_integration(client, app):
    org = register_org(client, org_name="Billing GL Mill", owner_email="owner.bill6@feedmill.com")
    tok = org["access_token"]

    # Seed Phase 5 COA so SaaS invoices & payments automatically post balanced double-entry GL journals!
    assert client.post("/api/v1/accounting/accounts/seed-template", headers=auth_headers(tok)).status_code == 201

    # Upgrade to Professional -> generates SAAS-INV + posts balanced GL invoice journal
    up = client.post(
        "/api/v1/saas/subscription/change-plan",
        headers=auth_headers(tok),
        json={"plan_code": "professional", "billing_cycle": "monthly", "discount_amount": "5000"},
    )
    assert up.status_code == 200
    inv = up.get_json()["invoice"]
    assert inv["status"] == "unpaid"
    assert inv["journal_entry_id"] is not None  # Phase 5 GL integration!

    # Downloadable PDF Invoice (%PDF-1.4)
    inv_pdf = client.get(f"/api/v1/saas/invoices/{inv['id']}/pdf", headers=auth_headers(tok))
    assert inv_pdf.status_code == 200 and inv_pdf.data.startswith(b"%PDF-1.4")

    # Live Stripe provider without credentials returns honest 503 (never fakes live payments!)
    stripe_attempt = client.post(
        "/api/v1/saas/payments/checkout",
        headers=auth_headers(tok),
        json={"subscription_invoice_id": inv["id"], "provider": "stripe"},
    )
    assert stripe_attempt.status_code == 503
    assert stripe_attempt.get_json()["error"]["code"] == "PAYMENT_PROVIDER_UNCONFIGURED"

    # 1. Sandbox Checkout + Failed Verification -> triggers Past Due + Grace Period (preserves org data)
    co_fail = client.post(
        "/api/v1/saas/payments/checkout",
        headers=auth_headers(tok),
        json={"subscription_invoice_id": inv["id"], "provider": "sandbox", "idempotency_key": "co-fail-1"},
    )
    assert co_fail.status_code == 201
    fail_cs = co_fail.get_json()["payment"]["checkout_session_id"]

    ver_fail = client.post(
        "/api/v1/saas/payments/verify",
        headers=auth_headers(tok),
        json={"checkout_session_id": fail_cs, "simulate_outcome": "failed", "failure_reason": "Insufficient funds"},
    )
    assert ver_fail.status_code == 200 and ver_fail.get_json()["payment"]["status"] == "failed"
    sub_after_fail = client.get("/api/v1/saas/subscription", headers=auth_headers(tok)).get_json()["subscription"]
    assert sub_after_fail["status"] == "past_due" and sub_after_fail["grace_period_ends_at"] is not None

    # 2. New Checkout + Signed Webhook Confirmation (invalid signature rejected; duplicate event idempotent!)
    co_ok = client.post(
        "/api/v1/saas/payments/checkout",
        headers=auth_headers(tok),
        json={"subscription_invoice_id": inv["id"], "provider": "sandbox", "idempotency_key": "co-ok-2"},
    )
    assert co_ok.status_code == 201
    pay_tx = co_ok.get_json()["payment"]

    wh_payload = json.dumps({
        "event_id": "evt_sbx_0001",
        "event_type": "payment.succeeded",
        "checkout_session_id": pay_tx["checkout_session_id"],
        "provider_payment_id": "sbx_pay_verified_01",
        "payment_method_summary": "Sandbox Webhook Transfer",
    }).encode("utf-8")

    # Invalid signature MUST be rejected with 401!
    bad_wh = client.post(
        "/api/v1/saas/webhooks/sandbox",
        data=wh_payload,
        content_type="application/json",
        headers={"X-Webhook-Signature": "sha256=deadbeef"},
    )
    assert bad_wh.status_code == 401

    # Valid signature confirms payment, reconciles invoice, activates subscription & posts GL!
    valid_sig = _sign_sandbox_webhook(app, wh_payload)
    good_wh = client.post(
        "/api/v1/saas/webhooks/sandbox",
        data=wh_payload,
        content_type="application/json",
        headers={"X-Webhook-Signature": valid_sig},
    )
    assert good_wh.status_code == 200 and good_wh.get_json()["status"] == "processed"

    # Replay of same webhook event_id MUST be ignored idempotently!
    dup_wh = client.post(
        "/api/v1/saas/webhooks/sandbox",
        data=wh_payload,
        content_type="application/json",
        headers={"X-Webhook-Signature": valid_sig},
    )
    assert dup_wh.status_code == 200 and dup_wh.get_json()["status"] == "duplicate_ignored"

    # Verify subscription active, invoice paid, PDF receipt works, and Trial Balance is balanced!
    assert client.get("/api/v1/saas/subscription", headers=auth_headers(tok)).get_json()["subscription"]["status"] == "active"
    rcpt_pdf = client.get(f"/api/v1/saas/payments/{pay_tx['id']}/receipt.pdf", headers=auth_headers(tok))
    assert rcpt_pdf.status_code == 200 and rcpt_pdf.data.startswith(b"%PDF-1.4")

    tb = client.get("/api/v1/finance/reports/trial-balance", headers=auth_headers(tok)).get_json()
    assert tb["summary"]["is_balanced"] is True

    # 3. Refund handling
    ref = client.post(
        f"/api/v1/saas/payments/{pay_tx['id']}/refund",
        headers=auth_headers(tok),
        json={"reason": "Customer requested plan refund"},
    )
    assert ref.status_code == 200 and ref.get_json()["payment"]["status"] == "refunded"
