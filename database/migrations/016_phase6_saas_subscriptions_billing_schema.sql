-- ============================================================================
-- Feed Mill ERP & Multi-Branch Inventory SaaS — Phase 6 SaaS Subscriptions,
-- Billing, Payment Gateway, Notifications & Platform Super Admin
-- Migration: 016_phase6_saas_subscriptions_billing_schema.sql
-- Extends existing subscriptions, user_profiles & journal_entries tables and
-- adds 9 normalized Phase 6 tables (76 + 9 = 85 PostgreSQL tables total).
-- ============================================================================

-- 1. SUBSCRIPTION PLANS (Configurable platform-level plan catalog)
CREATE TABLE IF NOT EXISTS subscription_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(40) NOT NULL,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    monthly_price NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (monthly_price >= 0),
    yearly_price NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (yearly_price >= 0),
    trial_days INTEGER NOT NULL DEFAULT 14 CHECK (trial_days >= 0),
    grace_period_days INTEGER NOT NULL DEFAULT 7 CHECK (grace_period_days >= 0),
    max_users INTEGER NOT NULL DEFAULT 10 CHECK (max_users > 0),
    max_branches INTEGER NOT NULL DEFAULT 3 CHECK (max_branches > 0),
    max_districts INTEGER NOT NULL DEFAULT 3 CHECK (max_districts > 0),
    max_storage_mb INTEGER NOT NULL DEFAULT 2048 CHECK (max_storage_mb > 0),
    max_monthly_transactions INTEGER NOT NULL DEFAULT 5000 CHECK (max_monthly_transactions > 0),
    max_reports INTEGER NOT NULL DEFAULT 500 CHECK (max_reports > 0),
    max_api_requests_per_min INTEGER NOT NULL DEFAULT 120 CHECK (max_api_requests_per_min > 0),
    features JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_public BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_subscription_plans_code UNIQUE (code)
);

-- Seed 4 configurable default plans (all prices, limits & features remain DB-configurable by Super Admin)
INSERT INTO subscription_plans (
    code, name, description, currency, monthly_price, yearly_price,
    trial_days, grace_period_days, max_users, max_branches, max_districts,
    max_storage_mb, max_monthly_transactions, max_reports, max_api_requests_per_min,
    features, is_active, is_public, sort_order
) VALUES
(
    'starter_trial',
    'Free / Trial',
    'Evaluate core multi-branch feed mill inventory, purchasing, sales, and foundational reporting.',
    'PKR', 0.0000, 0.0000, 30, 7, 50, 10, 10, 2048, 5000, 250, 120,
    '{"inventory": true, "production": true, "purchases": true, "sales": true, "accounting": true, "payroll": true, "advanced_reports": true, "priority_support": false}'::jsonb,
    TRUE, TRUE, 1
),
(
    'basic',
    'Basic',
    'Multi-branch inventory, production manufacturing, purchasing, sales, and core financial reports.',
    'PKR', 15000.0000, 150000.0000, 14, 7, 15, 5, 3, 5120, 15000, 1000, 240,
    '{"inventory": true, "production": true, "purchases": true, "sales": true, "accounting": true, "payroll": false, "advanced_reports": false, "priority_support": false}'::jsonb,
    TRUE, TRUE, 2
),
(
    'professional',
    'Professional',
    'Full feed mill ERP including production QC, double-entry accounting, AP/AR, payroll, and all 18 financial reports.',
    'PKR', 35000.0000, 350000.0000, 14, 10, 100, 25, 10, 20480, 100000, 5000, 600,
    '{"inventory": true, "production": true, "purchases": true, "sales": true, "accounting": true, "payroll": true, "advanced_reports": true, "priority_support": false}'::jsonb,
    TRUE, TRUE, 3
),
(
    'enterprise',
    'Enterprise',
    'High-volume multi-district feed mill groups with custom limits, full ERP suite, and priority onboarding.',
    'PKR', 85000.0000, 850000.0000, 30, 14, 500, 100, 50, 102400, 1000000, 50000, 2000,
    '{"inventory": true, "production": true, "purchases": true, "sales": true, "accounting": true, "payroll": true, "advanced_reports": true, "priority_support": true}'::jsonb,
    TRUE, TRUE, 4
)
ON CONFLICT (code) DO NOTHING;

-- Extend existing user_profiles with dedicated platform Super Admin flag (strictly backend-controlled)
ALTER TABLE user_profiles
    ADD COLUMN IF NOT EXISTS is_platform_super_admin BOOLEAN NOT NULL DEFAULT FALSE;

-- Extend existing subscriptions table (preserve existing table & data, zero duplication)
ALTER TABLE subscriptions DROP CONSTRAINT IF EXISTS subscriptions_plan_code_check;
ALTER TABLE subscriptions DROP CONSTRAINT IF EXISTS ck_subscriptions_plan;
ALTER TABLE subscriptions DROP CONSTRAINT IF EXISTS subscriptions_status_check;
ALTER TABLE subscriptions DROP CONSTRAINT IF EXISTS ck_subscriptions_status;

ALTER TABLE subscriptions
    ADD COLUMN IF NOT EXISTS plan_id UUID REFERENCES subscription_plans(id) ON DELETE RESTRICT,
    ADD COLUMN IF NOT EXISTS billing_cycle VARCHAR(16) NOT NULL DEFAULT 'monthly' CHECK (billing_cycle IN ('monthly', 'yearly')),
    ADD COLUMN IF NOT EXISTS max_districts INTEGER NOT NULL DEFAULT 10 CHECK (max_districts > 0),
    ADD COLUMN IF NOT EXISTS max_storage_mb INTEGER NOT NULL DEFAULT 2048 CHECK (max_storage_mb > 0),
    ADD COLUMN IF NOT EXISTS max_monthly_transactions INTEGER NOT NULL DEFAULT 5000 CHECK (max_monthly_transactions > 0),
    ADD COLUMN IF NOT EXISTS grace_period_ends_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS next_billing_date TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS auto_renew BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS billing_email VARCHAR(255),
    ADD COLUMN IF NOT EXISTS billing_company_name VARCHAR(200),
    ADD COLUMN IF NOT EXISTS billing_tax_id VARCHAR(100),
    ADD COLUMN IF NOT EXISTS billing_address TEXT;

ALTER TABLE subscriptions
    ADD CONSTRAINT ck_subscriptions_status_v6 CHECK (
        status IN ('trial', 'trialing', 'active', 'past_due', 'suspended', 'cancelled', 'canceled', 'expired', 'paused')
    );

-- Backfill plan_id on any existing subscriptions
UPDATE subscriptions s
SET plan_id = p.id
FROM subscription_plans p
WHERE s.plan_id IS NULL AND p.code = s.plan_code;

-- Extend journal_entries.source_type for SaaS Subscription Billing GL integration
ALTER TABLE journal_entries DROP CONSTRAINT IF EXISTS journal_entries_source_type_check;
ALTER TABLE journal_entries
    ADD CONSTRAINT journal_entries_source_type_check CHECK (source_type IN (
        'manual', 'supplier_invoice', 'supplier_credit_note', 'supplier_payment',
        'customer_invoice', 'customer_credit_note', 'customer_payment',
        'cash_bank_transaction', 'expense', 'inventory_transaction',
        'production_batch', 'sales_dispatch', 'payroll_run', 'payroll_payment',
        'period_closing', 'reversal',
        'subscription_invoice', 'subscription_payment'
    ));

-- 2. SUBSCRIPTION HISTORY (Immutable audit trail of subscription lifecycle transitions)
CREATE TABLE IF NOT EXISTS subscription_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    subscription_id UUID NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    event_type VARCHAR(40) NOT NULL CHECK (event_type IN (
        'trial_started', 'activated', 'upgraded', 'downgraded', 'renewed',
        'past_due', 'grace_started', 'suspended', 'cancelled', 'expired',
        'reactivated', 'plan_assigned', 'limits_updated'
    )),
    old_plan_code VARCHAR(40),
    new_plan_code VARCHAR(40),
    old_status VARCHAR(24),
    new_status VARCHAR(24),
    billing_cycle VARCHAR(16),
    reason TEXT,
    actor_user_id UUID,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sub_hist_org_created ON subscription_history (organization_id, created_at DESC);

-- 3. SUBSCRIPTION INVOICES (Separate from Phase 4/5 customer sales invoices)
CREATE TABLE IF NOT EXISTS subscription_invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    subscription_id UUID NOT NULL REFERENCES subscriptions(id) ON DELETE RESTRICT,
    invoice_number VARCHAR(80) NOT NULL,
    invoice_date DATE NOT NULL DEFAULT CURRENT_DATE,
    due_date DATE NOT NULL,
    billing_period_start DATE NOT NULL,
    billing_period_end DATE NOT NULL,
    plan_code VARCHAR(40) NOT NULL,
    plan_name_snapshot VARCHAR(140) NOT NULL,
    billing_cycle VARCHAR(16) NOT NULL CHECK (billing_cycle IN ('monthly', 'yearly')),
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    subtotal NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (subtotal >= 0),
    discount_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (discount_amount >= 0),
    tax_rate_percent NUMERIC(8, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_rate_percent >= 0 AND tax_rate_percent <= 100),
    tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (total_amount >= 0),
    paid_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (paid_amount >= 0),
    balance_due NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (balance_due >= 0),
    status VARCHAR(24) NOT NULL DEFAULT 'unpaid' CHECK (status IN (
        'draft', 'unpaid', 'paid', 'past_due', 'void', 'refunded'
    )),
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_sub_inv_num UNIQUE (invoice_number),
    CONSTRAINT fk_sub_inv_je
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sub_inv_org_idemp
    ON subscription_invoices (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_sub_inv_org_status ON subscription_invoices (organization_id, status, invoice_date DESC);

-- 4. PAYMENT TRANSACTIONS (Provider-independent; NEVER stores raw card details)
CREATE TABLE IF NOT EXISTS payment_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    subscription_id UUID NOT NULL REFERENCES subscriptions(id) ON DELETE RESTRICT,
    subscription_invoice_id UUID REFERENCES subscription_invoices(id) ON DELETE RESTRICT,
    provider VARCHAR(40) NOT NULL DEFAULT 'sandbox',
    provider_mode VARCHAR(20) NOT NULL DEFAULT 'sandbox' CHECK (provider_mode IN ('sandbox', 'live')),
    checkout_session_id VARCHAR(160),
    provider_payment_id VARCHAR(160),
    provider_refund_id VARCHAR(160),
    amount NUMERIC(18, 4) NOT NULL CHECK (amount >= 0),
    refund_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000 CHECK (refund_amount >= 0),
    currency VARCHAR(10) NOT NULL DEFAULT 'PKR',
    status VARCHAR(24) NOT NULL DEFAULT 'checkout_created' CHECK (status IN (
        'pending', 'checkout_created', 'verified', 'succeeded', 'failed', 'refunded', 'cancelled'
    )),
    payment_method_summary VARCHAR(120),
    receipt_number VARCHAR(80),
    failure_reason TEXT,
    verified_at TIMESTAMPTZ,
    refunded_at TIMESTAMPTZ,
    journal_entry_id UUID,
    idempotency_key VARCHAR(120),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_pay_tx_checkout UNIQUE (checkout_session_id),
    CONSTRAINT fk_pay_tx_je
        FOREIGN KEY (organization_id, journal_entry_id)
        REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_pay_tx_org_idemp
    ON payment_transactions (organization_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_pay_tx_org_status ON payment_transactions (organization_id, status, created_at DESC);

-- 5. PAYMENT WEBHOOK EVENTS (Signature verification & idempotent webhook processing)
CREATE TABLE IF NOT EXISTS payment_webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider VARCHAR(40) NOT NULL,
    event_id VARCHAR(160) NOT NULL,
    event_type VARCHAR(80) NOT NULL,
    signature_valid BOOLEAN NOT NULL DEFAULT FALSE,
    payload_hash VARCHAR(128) NOT NULL,
    processing_status VARCHAR(24) NOT NULL DEFAULT 'received' CHECK (processing_status IN (
        'received', 'processed', 'ignored', 'failed'
    )),
    organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
    payment_transaction_id UUID REFERENCES payment_transactions(id) ON DELETE SET NULL,
    error_message TEXT,
    processed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_webhook_provider_event UNIQUE (provider, event_id)
);

-- 6. ORGANIZATION USAGE SNAPSHOTS
CREATE TABLE IF NOT EXISTS organization_usage_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    period_month VARCHAR(7) NOT NULL, -- YYYY-MM
    users_count INTEGER NOT NULL DEFAULT 0,
    branches_count INTEGER NOT NULL DEFAULT 0,
    districts_count INTEGER NOT NULL DEFAULT 0,
    storage_mb NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    monthly_transactions_count INTEGER NOT NULL DEFAULT 0,
    reports_generated_count INTEGER NOT NULL DEFAULT 0,
    api_requests_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_usage_org_month UNIQUE (organization_id, period_month)
);

-- 7. PLATFORM NOTIFICATIONS (In-app & configurable email delivery tracking)
CREATE TABLE IF NOT EXISTS platform_notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    event_type VARCHAR(48) NOT NULL CHECK (event_type IN (
        'trial_starting', 'trial_ending_soon', 'subscription_activated',
        'payment_successful', 'payment_failed', 'subscription_renewal',
        'subscription_expiry', 'grace_period_ending', 'plan_changed', 'usage_limit_reached'
    )),
    channel VARCHAR(16) NOT NULL DEFAULT 'in_app' CHECK (channel IN ('in_app', 'email')),
    recipient_email VARCHAR(255),
    title VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    delivery_status VARCHAR(28) NOT NULL DEFAULT 'sent' CHECK (delivery_status IN (
        'pending', 'sent', 'failed', 'read', 'skipped_unconfigured'
    )),
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    read_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notif_org_created ON platform_notifications (organization_id, created_at DESC);

-- 8. PLATFORM AUDIT LOGS (Super Admin governance trail)
CREATE TABLE IF NOT EXISTS platform_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id UUID NOT NULL,
    target_organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
    action VARCHAR(120) NOT NULL,
    resource_type VARCHAR(80) NOT NULL,
    resource_id UUID,
    reason TEXT,
    ip_address VARCHAR(64),
    user_agent VARCHAR(300),
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_plat_audit_created ON platform_audit_logs (created_at DESC);

-- 9. PLATFORM SETTINGS (Configurable tax, currency, grace period, gateway & email provider status)
CREATE TABLE IF NOT EXISTS platform_settings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    key VARCHAR(80) NOT NULL,
    value JSONB NOT NULL DEFAULT '{}'::jsonb,
    description TEXT,
    updated_by UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_platform_settings_key UNIQUE (key)
);

INSERT INTO platform_settings (key, value, description) VALUES
('billing_defaults', '{"currency": "PKR", "tax_rate_percent": 0, "default_grace_days": 7, "payment_provider": "sandbox", "email_provider": "unconfigured"}'::jsonb, 'Default SaaS billing, tax, payment gateway, and email provider configuration')
ON CONFLICT (key) DO NOTHING;

-- Attach updated_at triggers to all 9 new Phase 6 tables
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'subscription_plans',
        'subscription_history',
        'subscription_invoices',
        'payment_transactions',
        'payment_webhook_events',
        'organization_usage_snapshots',
        'platform_notifications',
        'platform_audit_logs',
        'platform_settings'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON %I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            tbl, tbl
        );
    END LOOP;
END $$;
