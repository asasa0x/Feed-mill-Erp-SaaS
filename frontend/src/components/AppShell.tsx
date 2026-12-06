"use client";

import React, { useEffect, useRef } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  ArrowDownToLine,
  ArrowLeftRight,
  ArrowUpFromLine,
  Banknote,
  BarChart3,
  Bell,
  BookMarked,
  BookOpen,
  Boxes,
  Briefcase,
  Building2,
  Calculator,
  CalendarClock,
  CheckCheck,
  ClipboardCheck,
  ClipboardList,
  Coins,
  CreditCard,
  Crown,
  Factory,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  Gauge,
  History,
  Landmark,
  Layers,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Package,
  PackageCheck,
  Percent,
  Receipt,
  ReceiptText,
  RotateCcw,
  Scale,
  Settings,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  TrendingUp,
  Truck,
  UserCheck,
  UserCircle,
  Users,
  Wallet,
  Warehouse as WarehouseIcon,
  Wrench,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  module: "admin" | "accountant" | "both" | "super_admin";
  group: "core" | "inventory" | "production" | "purchases" | "sales" | "accounting" | "finance" | "payroll" | "billing" | "super_admin" | "account";
  requiredPermission?: string;
}

const NAV_ITEMS: NavItem[] = [
  // Core Admin
  {
    href: "/admin",
    label: "Admin Dashboard",
    icon: LayoutDashboard,
    module: "admin",
    group: "core",
    requiredPermission: "admin.dashboard.read",
  },
  {
    href: "/admin/organization",
    label: "Organization Settings",
    icon: Settings,
    module: "admin",
    group: "core",
    requiredPermission: "org.read",
  },
  {
    href: "/admin/districts",
    label: "Districts",
    icon: MapPin,
    module: "admin",
    group: "core",
    requiredPermission: "district.read",
  },
  {
    href: "/admin/branches",
    label: "Branches",
    icon: Factory,
    module: "admin",
    group: "core",
    requiredPermission: "branch.read",
  },
  {
    href: "/admin/users",
    label: "Users & Assignments",
    icon: Users,
    module: "admin",
    group: "core",
    requiredPermission: "user.read",
  },
  {
    href: "/admin/permissions",
    label: "Permissions",
    icon: ShieldCheck,
    module: "admin",
    group: "core",
    requiredPermission: "permission.read",
  },

  // Inventory Management (Phase 2 — inside Admin module)
  {
    href: "/admin/inventory",
    label: "Inventory Dashboard",
    icon: Boxes,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/raw-materials",
    label: "Raw Materials",
    icon: Package,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/finished-products",
    label: "Finished Feed Products",
    icon: PackageCheck,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/categories",
    label: "Product Categories",
    icon: Layers,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/units-packaging",
    label: "Units & Packaging",
    icon: Scale,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/warehouses",
    label: "Warehouses",
    icon: WarehouseIcon,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/opening-stock",
    label: "Opening Stock",
    icon: ClipboardList,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/stock-in",
    label: "Stock In",
    icon: ArrowDownToLine,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/stock-out",
    label: "Stock Out",
    icon: ArrowUpFromLine,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/adjustments",
    label: "Stock Adjustments",
    icon: SlidersHorizontal,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/transfers",
    label: "Stock Transfers",
    icon: ArrowLeftRight,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/ledger",
    label: "Stock Ledger",
    icon: BookOpen,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },
  {
    href: "/admin/inventory/reports",
    label: "Inventory Reports",
    icon: BarChart3,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.reports",
  },
  {
    href: "/admin/inventory/alerts",
    label: "Low Stock Alerts",
    icon: AlertTriangle,
    module: "admin",
    group: "inventory",
    requiredPermission: "inventory.view",
  },

  // Production & Manufacturing (Phase 3 — inside Admin module)
  {
    href: "/admin/production",
    label: "Production Dashboard",
    icon: Gauge,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/formulas",
    label: "Formulas / BOM",
    icon: FlaskConical,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/plans",
    label: "Production Planning",
    icon: ClipboardList,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/requirements",
    label: "Material Requirements",
    icon: Scale,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/schedule",
    label: "Production Schedule",
    icon: CalendarClock,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/batches",
    label: "Production Batches",
    icon: Wrench,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/material-issues",
    label: "Material Issue",
    icon: ArrowUpFromLine,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/consumption",
    label: "Material Consumption",
    icon: Activity,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/material-returns",
    label: "Material Returns",
    icon: RotateCcw,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/outputs",
    label: "Production Output",
    icon: PackageCheck,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/wastage-variance",
    label: "Wastage & Variance",
    icon: Trash2,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/quality-control",
    label: "Quality Control (QC)",
    icon: ClipboardCheck,
    module: "admin",
    group: "production",
    requiredPermission: "production.view",
  },
  {
    href: "/admin/production/costs",
    label: "Production Costs",
    icon: Coins,
    module: "admin",
    group: "production",
    requiredPermission: "production.view_costs",
  },
  {
    href: "/admin/production/reports",
    label: "Production Reports",
    icon: BarChart3,
    module: "admin",
    group: "production",
    requiredPermission: "production.view_reports",
  },

  // Purchases & Suppliers (Phase 4 — inside Admin module)
  {
    href: "/admin/purchases/suppliers",
    label: "Suppliers",
    icon: Truck,
    module: "admin",
    group: "purchases",
    requiredPermission: "suppliers.view",
  },
  {
    href: "/admin/purchases/requisitions",
    label: "Purchase Requisitions",
    icon: FileText,
    module: "admin",
    group: "purchases",
    requiredPermission: "purchases.view",
  },
  {
    href: "/admin/purchases/orders",
    label: "Purchase Orders",
    icon: ShoppingBag,
    module: "admin",
    group: "purchases",
    requiredPermission: "purchases.view",
  },
  {
    href: "/admin/purchases/receiving",
    label: "Purchase Receiving",
    icon: ArrowDownToLine,
    module: "admin",
    group: "purchases",
    requiredPermission: "purchases.view",
  },
  {
    href: "/admin/purchases/history",
    label: "Purchase History",
    icon: History,
    module: "admin",
    group: "purchases",
    requiredPermission: "purchases.view",
  },
  {
    href: "/admin/purchases/reports",
    label: "Purchase Reports",
    icon: BarChart3,
    module: "admin",
    group: "purchases",
    requiredPermission: "purchases.reports",
  },

  // Sales & Customers (Phase 4 — inside Admin module)
  {
    href: "/admin/sales/customers",
    label: "Customers",
    icon: UserCheck,
    module: "admin",
    group: "sales",
    requiredPermission: "customers.view",
  },
  {
    href: "/admin/sales/quotations",
    label: "Sales Quotations",
    icon: Receipt,
    module: "admin",
    group: "sales",
    requiredPermission: "sales.view",
  },
  {
    href: "/admin/sales/orders",
    label: "Sales Orders",
    icon: ShoppingCart,
    module: "admin",
    group: "sales",
    requiredPermission: "sales.view",
  },
  {
    href: "/admin/sales/fulfillment",
    label: "Sales Fulfillment",
    icon: Truck,
    module: "admin",
    group: "sales",
    requiredPermission: "sales.view",
  },
  {
    href: "/admin/sales/dispatches",
    label: "Dispatch History",
    icon: History,
    module: "admin",
    group: "sales",
    requiredPermission: "sales.view",
  },
  {
    href: "/admin/sales/reports",
    label: "Sales Reports",
    icon: BarChart3,
    module: "admin",
    group: "sales",
    requiredPermission: "sales.reports",
  },

  // Accounting (Phase 5 — Admin)
  { href: "/admin/accounting/chart-of-accounts", label: "Chart of Accounts", icon: BookOpen, module: "admin", group: "accounting", requiredPermission: "accounting.coa.view" },
  { href: "/admin/accounting/general-ledger", label: "General Ledger", icon: BookMarked, module: "admin", group: "accounting", requiredPermission: "accounting.ledger.view" },
  { href: "/admin/accounting/journals", label: "Journal Entries", icon: FileSpreadsheet, module: "admin", group: "accounting", requiredPermission: "accounting.journals.view" },
  { href: "/admin/accounting/journal-approvals", label: "Journal Approvals", icon: ClipboardCheck, module: "admin", group: "accounting", requiredPermission: "accounting.journals.approve" },
  { href: "/admin/accounting/trial-balance", label: "Trial Balance", icon: Scale, module: "admin", group: "accounting", requiredPermission: "finance.reports.view" },
  { href: "/admin/accounting/balance-sheet", label: "Balance Sheet", icon: Landmark, module: "admin", group: "accounting", requiredPermission: "finance.reports.view" },
  { href: "/admin/accounting/profit-and-loss", label: "Profit & Loss", icon: TrendingUp, module: "admin", group: "accounting", requiredPermission: "finance.reports.view" },
  { href: "/admin/accounting/cash-flow", label: "Cash Flow", icon: Banknote, module: "admin", group: "accounting", requiredPermission: "finance.reports.view" },

  // Finance (Phase 5 — Admin)
  { href: "/admin/finance/payables", label: "Accounts Payable", icon: ReceiptText, module: "admin", group: "finance", requiredPermission: "finance.ap.view" },
  { href: "/admin/finance/supplier-invoices", label: "Supplier Invoices", icon: FileText, module: "admin", group: "finance", requiredPermission: "finance.ap.view" },
  { href: "/admin/finance/supplier-payments", label: "Supplier Payments", icon: CreditCard, module: "admin", group: "finance", requiredPermission: "finance.ap.view" },
  { href: "/admin/finance/receivables", label: "Accounts Receivable", icon: FileCheck2, module: "admin", group: "finance", requiredPermission: "finance.ar.view" },
  { href: "/admin/finance/customer-invoices", label: "Customer Invoices", icon: Receipt, module: "admin", group: "finance", requiredPermission: "finance.ar.view" },
  { href: "/admin/finance/customer-payments", label: "Customer Payments", icon: Banknote, module: "admin", group: "finance", requiredPermission: "finance.ar.view" },
  { href: "/admin/finance/cash-bank", label: "Cash & Bank", icon: Landmark, module: "admin", group: "finance", requiredPermission: "finance.cash_bank.view" },
  { href: "/admin/finance/bank-reconciliation", label: "Bank Reconciliation", icon: CheckCheck, module: "admin", group: "finance", requiredPermission: "finance.cash_bank.view" },
  { href: "/admin/finance/expenses", label: "Expense Management", icon: Coins, module: "admin", group: "finance", requiredPermission: "finance.expenses.view" },
  { href: "/admin/finance/taxes", label: "Tax & Periods", icon: Percent, module: "admin", group: "finance", requiredPermission: "accounting.coa.view" },
  { href: "/admin/finance/reports", label: "Financial Reports (18)", icon: BarChart3, module: "admin", group: "finance", requiredPermission: "finance.reports.view" },

  // Payroll (Phase 5 — Admin)
  { href: "/admin/payroll/employees", label: "Employees", icon: Users, module: "admin", group: "payroll", requiredPermission: "payroll.employees.view" },
  { href: "/admin/payroll/salary-structures", label: "Salary Structures", icon: Briefcase, module: "admin", group: "payroll", requiredPermission: "payroll.salaries.view" },
  { href: "/admin/payroll/processing", label: "Payroll Processing", icon: Calculator, module: "admin", group: "payroll", requiredPermission: "payroll.runs.manage" },
  { href: "/admin/payroll/approvals", label: "Payroll Approvals", icon: ClipboardCheck, module: "admin", group: "payroll", requiredPermission: "payroll.runs.approve" },
  { href: "/admin/payroll/payments", label: "Payroll Payments", icon: Wallet, module: "admin", group: "payroll", requiredPermission: "payroll.payments.manage" },
  { href: "/admin/payroll/payslips", label: "Payslips", icon: FileText, module: "admin", group: "payroll", requiredPermission: "payroll.salaries.view" },
  { href: "/admin/payroll/reports", label: "Payroll Reports", icon: BarChart3, module: "admin", group: "payroll", requiredPermission: "payroll.salaries.view" },

  // Accountant Module
  {
    href: "/accountant",
    label: "Accountant Dashboard",
    icon: Calculator,
    module: "accountant",
    group: "core",
    requiredPermission: "accountant.dashboard.read",
  },
  {
    href: "/accountant/commercial",
    label: "Purchases & Sales (Read-Only)",
    icon: BarChart3,
    module: "accountant",
    group: "core",
    requiredPermission: "accountant.purchases.view",
  },
  // Accounting (Phase 5 — Accountant)
  { href: "/accountant/accounting/chart-of-accounts", label: "Chart of Accounts", icon: BookOpen, module: "accountant", group: "accounting", requiredPermission: "accountant.coa.view" },
  { href: "/accountant/accounting/general-ledger", label: "General Ledger", icon: BookMarked, module: "accountant", group: "accounting", requiredPermission: "accountant.ledger.view" },
  { href: "/accountant/accounting/journals", label: "Journal Entries", icon: FileSpreadsheet, module: "accountant", group: "accounting", requiredPermission: "accountant.journals.view" },
  { href: "/accountant/accounting/journal-approvals", label: "Journal Approvals", icon: ClipboardCheck, module: "accountant", group: "accounting", requiredPermission: "accountant.journals.approve" },
  { href: "/accountant/accounting/trial-balance", label: "Trial Balance", icon: Scale, module: "accountant", group: "accounting", requiredPermission: "accountant.reports.view" },
  { href: "/accountant/accounting/balance-sheet", label: "Balance Sheet", icon: Landmark, module: "accountant", group: "accounting", requiredPermission: "accountant.reports.view" },
  { href: "/accountant/accounting/profit-and-loss", label: "Profit & Loss", icon: TrendingUp, module: "accountant", group: "accounting", requiredPermission: "accountant.reports.view" },
  { href: "/accountant/accounting/cash-flow", label: "Cash Flow", icon: Banknote, module: "accountant", group: "accounting", requiredPermission: "accountant.reports.view" },

  // Finance (Phase 5 — Accountant)
  { href: "/accountant/finance/payables", label: "Accounts Payable", icon: ReceiptText, module: "accountant", group: "finance", requiredPermission: "accountant.invoices.manage" },
  { href: "/accountant/finance/supplier-invoices", label: "Supplier Invoices", icon: FileText, module: "accountant", group: "finance", requiredPermission: "accountant.invoices.manage" },
  { href: "/accountant/finance/supplier-payments", label: "Supplier Payments", icon: CreditCard, module: "accountant", group: "finance", requiredPermission: "accountant.payments.record" },
  { href: "/accountant/finance/receivables", label: "Accounts Receivable", icon: FileCheck2, module: "accountant", group: "finance", requiredPermission: "accountant.invoices.manage" },
  { href: "/accountant/finance/customer-invoices", label: "Customer Invoices", icon: Receipt, module: "accountant", group: "finance", requiredPermission: "accountant.invoices.manage" },
  { href: "/accountant/finance/customer-payments", label: "Customer Payments", icon: Banknote, module: "accountant", group: "finance", requiredPermission: "accountant.payments.record" },
  { href: "/accountant/finance/cash-bank", label: "Cash & Bank", icon: Landmark, module: "accountant", group: "finance", requiredPermission: "accountant.payments.record" },
  { href: "/accountant/finance/bank-reconciliation", label: "Bank Reconciliation", icon: CheckCheck, module: "accountant", group: "finance", requiredPermission: "accountant.payments.record" },
  { href: "/accountant/finance/expenses", label: "Expense Management", icon: Coins, module: "accountant", group: "finance", requiredPermission: "accountant.payments.record" },
  { href: "/accountant/finance/taxes", label: "Tax & Periods", icon: Percent, module: "accountant", group: "finance", requiredPermission: "accountant.coa.view" },
  { href: "/accountant/finance/reports", label: "Financial Reports (18)", icon: BarChart3, module: "accountant", group: "finance", requiredPermission: "accountant.reports.view" },

  // Payroll (Phase 5 — Accountant, permission-gated)
  { href: "/accountant/payroll/employees", label: "Employees", icon: Users, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.manage" },
  { href: "/accountant/payroll/salary-structures", label: "Salary Structures", icon: Briefcase, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.salaries.view" },
  { href: "/accountant/payroll/processing", label: "Payroll Processing", icon: Calculator, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.manage" },
  { href: "/accountant/payroll/approvals", label: "Payroll Approvals", icon: ClipboardCheck, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.approve" },
  { href: "/accountant/payroll/payments", label: "Payroll Payments", icon: Wallet, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.manage" },
  { href: "/accountant/payroll/payslips", label: "Payslips", icon: FileText, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.salaries.view" },
  { href: "/accountant/payroll/reports", label: "Payroll Reports", icon: BarChart3, module: "accountant", group: "payroll", requiredPermission: "accountant.payroll.salaries.view" },

  // SaaS Subscriptions & Billing (Phase 6 — Admin)
  { href: "/admin/billing", label: "Billing Dashboard", icon: CreditCard, module: "admin", group: "billing", requiredPermission: "subscription.view" },
  { href: "/admin/billing/plans", label: "Plans & Comparison", icon: Sparkles, module: "admin", group: "billing", requiredPermission: "subscription.view" },
  { href: "/admin/billing/subscription", label: "My Subscription", icon: ShieldCheck, module: "admin", group: "billing", requiredPermission: "subscription.view" },
  { href: "/admin/billing/invoices", label: "Invoices & Payments", icon: ReceiptText, module: "admin", group: "billing", requiredPermission: "billing.view" },
  { href: "/admin/billing/usage", label: "Usage & Limits", icon: Gauge, module: "admin", group: "billing", requiredPermission: "usage.view" },
  { href: "/admin/billing/notifications", label: "Notifications", icon: Bell, module: "admin", group: "billing", requiredPermission: "notifications.view" },

  // Accountant Read-Only Billing (Phase 6)
  { href: "/accountant/billing", label: "SaaS Billing (Read-Only)", icon: CreditCard, module: "accountant", group: "billing", requiredPermission: "accountant.billing.view" },

  // Platform Super Admin (Phase 6 — strictly visible only when session.is_platform_super_admin)
  { href: "/super-admin", label: "Platform Dashboard", icon: Crown, module: "super_admin", group: "super_admin" },
  { href: "/super-admin/organizations", label: "Organizations", icon: Building2, module: "super_admin", group: "super_admin" },
  { href: "/super-admin/subscriptions", label: "Plans & Subscriptions", icon: CreditCard, module: "super_admin", group: "super_admin" },
  { href: "/super-admin/audit-logs", label: "Platform Audit Logs", icon: ShieldCheck, module: "super_admin", group: "super_admin" },

  // Profile (Both Modules)
  {
    href: "/profile",
    label: "Profile Settings",
    icon: UserCircle,
    module: "both",
    group: "account",
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { session, hasPermission, logout } = useAuth();
  const pathname = usePathname();
  const drawerRef = useRef<HTMLDialogElement>(null);

  const closeDrawer = () => {
    const el = drawerRef.current;
    if (el && el.open) el.close();
  };

  const openDrawer = () => {
    const el = drawerRef.current;
    if (el && !el.open) el.showModal();
  };

  useEffect(() => {
    closeDrawer();
  }, [pathname]);

  if (!session) return null;

  const visibleItems = NAV_ITEMS.filter((item) => {
    if (item.module === "super_admin") return Boolean(session.is_platform_super_admin);
    if (item.module !== "both" && item.module !== session.module) return false;
    if (item.requiredPermission && !hasPermission(item.requiredPermission)) {
      return false;
    }
    return true;
  });

  const coreItems = visibleItems.filter((i) => i.group === "core");
  const inventoryItems = visibleItems.filter((i) => i.group === "inventory");
  const productionItems = visibleItems.filter((i) => i.group === "production");
  const purchaseItems = visibleItems.filter((i) => i.group === "purchases");
  const salesItems = visibleItems.filter((i) => i.group === "sales");
  const accountingItems = visibleItems.filter((i) => i.group === "accounting");
  const financeItems = visibleItems.filter((i) => i.group === "finance");
  const payrollItems = visibleItems.filter((i) => i.group === "payroll");
  const billingItems = visibleItems.filter((i) => i.group === "billing");
  const superAdminItems = visibleItems.filter((i) => i.group === "super_admin");
  const accountItems = visibleItems.filter((i) => i.group === "account");

  const renderGroup = (
    title: string,
    items: NavItem[],
    onNavigate?: () => void
  ) => {
    if (items.length === 0) return null;
    return (
      <div className="mb-4">
        <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          {title}
        </div>
        <div className="space-y-0.5">
          {items.map((item) => {
            const Icon = item.icon;
            const exactOnly =
              item.href === "/admin" ||
              item.href === "/admin/inventory" ||
              item.href === "/admin/production" ||
              item.href === "/admin/billing" ||
              item.href === "/super-admin" ||
              item.href === "/accountant";
            const active = exactOnly
              ? pathname === item.href
              : pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-10 items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-emerald-700 text-white shadow-sm"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </div>
      </div>
    );
  };

  const renderNavLinks = (onNavigate?: () => void) => (
    <nav
      aria-label="Primary ERP navigation"
      className="flex-1 overflow-y-auto px-3 py-4"
    >
      {renderGroup(
        session.module === "admin" ? "Admin Module" : "Accountant Module",
        coreItems,
        onNavigate
      )}
      {renderGroup("Inventory Management", inventoryItems, onNavigate)}
      {renderGroup("Production & Manufacturing", productionItems, onNavigate)}
      {renderGroup("Purchases & Suppliers", purchaseItems, onNavigate)}
      {renderGroup("Sales & Customers", salesItems, onNavigate)}
      {renderGroup("Accounting & GL", accountingItems, onNavigate)}
      {renderGroup("Finance (AP / AR / Cash)", financeItems, onNavigate)}
      {renderGroup("Payroll & HR", payrollItems, onNavigate)}
      {renderGroup("Subscription & Billing", billingItems, onNavigate)}
      {renderGroup("Platform Super Admin", superAdminItems, onNavigate)}
      {renderGroup("Account", accountItems, onNavigate)}
    </nav>
  );

  return (
    <div className="flex min-h-dvh bg-slate-100">
      {/* Desktop persistent sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-900 text-slate-100 lg:flex">
        <div className="flex h-16 shrink-0 items-center gap-2.5 border-b border-slate-800 px-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-700 text-white">
            <Building2 className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-bold tracking-tight text-white">
              FeedMill ERP
            </p>
            <p className="truncate text-xs text-slate-400">
              {session.organization.name}
            </p>
          </div>
        </div>

        {renderNavLinks()}

        <div className="shrink-0 border-t border-slate-800 p-4">
          <div className="mb-3 rounded-lg bg-slate-800/80 p-3">
            <p className="truncate text-sm font-semibold text-white">
              {session.user.full_name}
            </p>
            <p className="truncate text-xs text-emerald-300">
              {session.user.role?.name || session.module}
            </p>
            <p className="mt-1 text-[11px] uppercase tracking-wider text-slate-400">
              Scope: {session.scope_level}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700 hover:text-white"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Mobile navigation drawer using native <dialog> */}
      <dialog
        ref={drawerRef}
        className="erp-drawer lg:hidden"
        aria-label="Mobile navigation drawer"
        onClick={(e) => {
          if (e.target === drawerRef.current) closeDrawer();
        }}
      >
        <div className="flex h-full flex-col">
          <div className="flex h-16 shrink-0 items-center justify-between border-b border-slate-800 px-4">
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-700 text-white">
                <Building2 className="h-4 w-4" aria-hidden="true" />
              </div>
              <span className="text-sm font-bold text-white">FeedMill ERP</span>
            </div>
            <button
              type="button"
              autoFocus
              onClick={closeDrawer}
              aria-label="Close navigation menu"
              className="rounded-lg p-2 text-slate-300 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
          {renderNavLinks(closeDrawer)}
          <div className="shrink-0 border-t border-slate-800 p-4">
            <p className="truncate text-sm font-semibold text-white">
              {session.user.full_name}
            </p>
            <p className="mb-3 truncate text-xs text-emerald-300">
              {session.user.role?.name}
            </p>
            <button
              type="button"
              onClick={() => {
                closeDrawer();
                void logout();
              }}
              className="flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign Out
            </button>
          </div>
        </div>
      </dialog>

      {/* Main content region */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={openDrawer}
              aria-label="Open navigation menu"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900">
                {session.organization.name}
              </p>
              <p className="truncate text-xs text-slate-500">
                {session.module === "admin"
                  ? "Admin Control Plane"
                  : "Accountant Portal"}{" "}
                · {session.organization.currency} · {session.organization.country}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800 sm:inline-flex">
              {session.user.role?.name}
            </span>
            <Link
              href="/profile"
              className="flex min-h-10 items-center gap-2 rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <UserCircle className="h-4 w-4 text-slate-500" aria-hidden="true" />
              <span className="hidden sm:inline">{session.user.full_name}</span>
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
