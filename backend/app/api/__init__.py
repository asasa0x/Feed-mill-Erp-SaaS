from app.api.accountant import accountant_bp
from app.api.accounting import accounting_bp
from app.api.auth import auth_bp
from app.api.branches import branches_bp
from app.api.dashboard import dashboard_bp
from app.api.districts import districts_bp
from app.api.finance import finance_bp
from app.api.financial_reports import financial_reports_bp
from app.api.health import health_bp
from app.api.inventory_catalog import inventory_catalog_bp
from app.api.inventory_reports import inventory_reports_bp
from app.api.inventory_stock import inventory_stock_bp
from app.api.inventory_transfers import inventory_transfers_bp
from app.api.commercial_reports import commercial_reports_bp
from app.api.organizations import organizations_bp
from app.api.payroll import payroll_bp
from app.api.permissions import permissions_bp
from app.api.production_batches import production_batches_bp
from app.api.production_formulas import production_formulas_bp
from app.api.production_reports import production_reports_bp
from app.api.purchases import purchases_bp
from app.api.sales import sales_bp
from app.api.subscriptions import saas_bp
from app.api.super_admin import super_admin_bp
from app.api.users import users_bp

ALL_BLUEPRINTS = [
    health_bp,
    auth_bp,
    organizations_bp,
    districts_bp,
    branches_bp,
    users_bp,
    permissions_bp,
    dashboard_bp,
    accountant_bp,
    inventory_catalog_bp,
    inventory_stock_bp,
    inventory_transfers_bp,
    inventory_reports_bp,
    production_formulas_bp,
    production_batches_bp,
    production_reports_bp,
    purchases_bp,
    sales_bp,
    commercial_reports_bp,
    accounting_bp,
    finance_bp,
    financial_reports_bp,
    payroll_bp,
    saas_bp,
    super_admin_bp,
]
