from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import secrets
from flask import current_app


class PaymentGatewayError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class CheckoutResult:
    provider: str
    provider_mode: str  # 'sandbox' | 'live'
    checkout_session_id: str
    checkout_url: str


@dataclass(frozen=True)
class VerificationResult:
    status: str  # 'succeeded' | 'failed'
    provider_payment_id: str | None
    payment_method_summary: str | None
    failure_reason: str | None = None


@dataclass(frozen=True)
class RefundResult:
    provider_refund_id: str
    amount: Decimal
    status: str


class PaymentGatewayProvider(ABC):
    name: str
    mode: str

    @abstractmethod
    def create_checkout_session(
        self, *, invoice_number: str, amount: Decimal, currency: str, customer_email: str | None
    ) -> CheckoutResult: ...

    @abstractmethod
    def verify_payment(
        self, *, checkout_session_id: str, simulate_outcome: str = "succeeded", failure_reason: str | None = None
    ) -> VerificationResult: ...

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature_header: str | None) -> bool: ...

    @abstractmethod
    def refund_payment(self, *, provider_payment_id: str, amount: Decimal, reason: str) -> RefundResult: ...


class SandboxPaymentProvider(PaymentGatewayProvider):
    """Safe sandbox/test payment provider using HMAC-SHA256 webhook verification (never simulates live charges)."""

    name = "sandbox"
    mode = "sandbox"

    def _webhook_secret(self) -> str:
        return str(
            current_app.config.get("PAYMENT_WEBHOOK_SECRET")
            or current_app.config.get("JWT_SECRET_KEY")
            or "sandbox-webhook-signing-secret"
        )

    def sign_payload(self, raw_body: bytes) -> str:
        digest = hmac.new(self._webhook_secret().encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return f"sha256={digest}"

    def create_checkout_session(
        self, *, invoice_number: str, amount: Decimal, currency: str, customer_email: str | None
    ) -> CheckoutResult:
        session_id = f"sbx_cs_{secrets.token_hex(12)}"
        return CheckoutResult(
            provider=self.name,
            provider_mode=self.mode,
            checkout_session_id=session_id,
            checkout_url=f"/admin/billing/invoices?checkout_session={session_id}&mode=sandbox",
        )

    def verify_payment(
        self, *, checkout_session_id: str, simulate_outcome: str = "succeeded", failure_reason: str | None = None
    ) -> VerificationResult:
        if not checkout_session_id.startswith("sbx_cs_"):
            raise PaymentGatewayError("INVALID_CHECKOUT_SESSION", "Unrecognized sandbox checkout session ID.", 400)
        if simulate_outcome == "failed":
            return VerificationResult(
                status="failed",
                provider_payment_id=None,
                payment_method_summary="Sandbox Test Method (Declined)",
                failure_reason=failure_reason or "Sandbox payment declined for verification testing.",
            )
        return VerificationResult(
            status="succeeded",
            provider_payment_id=f"sbx_pay_{secrets.token_hex(10)}",
            payment_method_summary="Sandbox Verified Payment (Test Mode)",
        )

    def verify_webhook_signature(self, raw_body: bytes, signature_header: str | None) -> bool:
        if not signature_header:
            return False
        expected = self.sign_payload(raw_body)
        return hmac.compare_digest(expected, signature_header.strip())

    def refund_payment(self, *, provider_payment_id: str, amount: Decimal, reason: str) -> RefundResult:
        return RefundResult(
            provider_refund_id=f"sbx_ref_{secrets.token_hex(10)}",
            amount=amount,
            status="refunded",
        )


class StripeCompatibleProvider(PaymentGatewayProvider):
    """Live provider interface requiring real STRIPE_SECRET_KEY & STRIPE_WEBHOOK_SECRET (never fakes live payments)."""

    name = "stripe"
    mode = "live"

    def _require_credentials(self) -> tuple[str, str]:
        api_key = str(current_app.config.get("STRIPE_SECRET_KEY", "")).strip()
        wh_secret = str(current_app.config.get("STRIPE_WEBHOOK_SECRET", "")).strip()
        if not api_key or not wh_secret:
            raise PaymentGatewayError(
                "PAYMENT_PROVIDER_UNCONFIGURED",
                "Live payment gateway credentials (STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET) are not configured. Use the sandbox provider in non-production testing.",
                503,
            )
        return api_key, wh_secret

    def create_checkout_session(self, *, invoice_number: str, amount: Decimal, currency: str, customer_email: str | None) -> CheckoutResult:
        self._require_credentials()
        raise PaymentGatewayError("LIVE_GATEWAY_NOT_CONNECTED", "Live Stripe API network integration requires verified merchant credentials.", 503)

    def verify_payment(self, *, checkout_session_id: str, simulate_outcome: str = "succeeded", failure_reason: str | None = None) -> VerificationResult:
        self._require_credentials()
        raise PaymentGatewayError("LIVE_GATEWAY_NOT_CONNECTED", "Live Stripe verification requires active merchant credentials.", 503)

    def verify_webhook_signature(self, raw_body: bytes, signature_header: str | None) -> bool:
        wh_secret = str(current_app.config.get("STRIPE_WEBHOOK_SECRET", "")).strip()
        if not wh_secret or not signature_header:
            return False
        expected = f"sha256={hmac.new(wh_secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()}"
        return hmac.compare_digest(expected, signature_header.strip())

    def refund_payment(self, *, provider_payment_id: str, amount: Decimal, reason: str) -> RefundResult:
        self._require_credentials()
        raise PaymentGatewayError("LIVE_GATEWAY_NOT_CONNECTED", "Live refund requires active merchant credentials.", 503)


def get_payment_provider(provider_name: str | None = None) -> PaymentGatewayProvider:
    name = (provider_name or current_app.config.get("PAYMENT_PROVIDER", "sandbox") or "sandbox").strip().lower()
    if name == "sandbox":
        return SandboxPaymentProvider()
    if name == "stripe":
        return StripeCompatibleProvider()
    raise PaymentGatewayError("UNSUPPORTED_PAYMENT_PROVIDER", f"Unsupported payment provider '{name}'.", 400)
