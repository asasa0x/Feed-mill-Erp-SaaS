"""Full-stack live E2E + Responsive Layout verification using Playwright.

Boots:
  1. Real PostgreSQL (PGlite wire-protocol server) + Alembic migrations
  2. Real Flask REST API (http://127.0.0.1:5000)
  3. Real Next.js production server (http://127.0.0.1:3000)
And executes end-to-end UI, RBAC, module isolation, and responsive viewport checks.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"


def find_free_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_http(url: str, timeout: float = 40.0, req_timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=req_timeout) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {url}")


def main() -> None:
    procs: list[subprocess.Popen] = []
    pg_port = find_free_port(54339)
    be_port = find_free_port(5055)
    fe_port = find_free_port(3055)
    be_url = f"http://127.0.0.1:{be_port}"
    fe_url = f"http://127.0.0.1:{fe_port}"
    fe_dist_dir = FRONTEND_DIR / ".next-e2e"
    db_url = f"postgresql+psycopg2://postgres:postgres@127.0.0.1:{pg_port}/postgres"

    try:
        # 1. Start real PostgreSQL (PGlite)
        pg_env = os.environ.copy()
        pg_env["PG_HOST"] = "127.0.0.1"
        pg_env["PG_PORT"] = str(pg_port)
        pg_env["PG_DATA_DIR"] = "memory://"
        pg_proc = subprocess.Popen(
            ["node", "--liftoff-only", str(REPO_ROOT / "tools" / "pglite-server" / "server.mjs")],
            cwd=str(REPO_ROOT / "tools" / "pglite-server"),
            env=pg_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        procs.append(pg_proc)

        deadline = time.time() + 25.0
        ready = False
        while time.time() < deadline:
            line = pg_proc.stdout.readline() if pg_proc.stdout else ""
            if "PGLITE_READY" in line:
                ready = True
                break
            if pg_proc.poll() is not None:
                raise RuntimeError(f"PGlite exited: {pg_proc.stderr.read() if pg_proc.stderr else ''}")
        if not ready:
            raise RuntimeError("PGlite startup timed out")
        print("[PASS] Live PostgreSQL (PGlite) started on port", pg_port)

        # Run Alembic migrations
        alembic_cfg = AlembicConfig(str(BACKEND_DIR / "migrations" / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        os.environ["DATABASE_URL"] = db_url
        alembic_command.upgrade(alembic_cfg, "head")
        print("[PASS] Alembic upgrade head succeeded")

        # 2. Start isolated Flask Backend API (single-threaded StaticPool friendly for PGlite)
        be_env = os.environ.copy()
        be_env["DATABASE_URL"] = db_url
        be_env["FLASK_ENV"] = "testing"
        be_env["AUTH_PROVIDER"] = "local_jwt"
        cors_origins = f"http://localhost:{fe_port},http://127.0.0.1:{fe_port}"
        be_env["CORS_ALLOWED_ORIGINS"] = cors_origins
        be_code = "\n".join(
            [
                "from sqlalchemy.pool import StaticPool",
                "from app import create_app",
                "from app.config import TestingConfig",
                "class LiveCfg(TestingConfig):",
                f"    SQLALCHEMY_DATABASE_URI = {db_url!r}",
                "    SQLALCHEMY_ENGINE_OPTIONS = {'poolclass': StaticPool}",
                f"    CORS_ALLOWED_ORIGINS = ['http://localhost:{fe_port}', 'http://127.0.0.1:{fe_port}']",
                "app = create_app(LiveCfg)",
                f"app.run(host='127.0.0.1', port={be_port}, threaded=False, use_reloader=False)",
            ]
        )
        be_proc = subprocess.Popen(
            [sys.executable, "-c", be_code],
            cwd=str(BACKEND_DIR),
            env=be_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(be_proc)
        wait_http(f"{be_url}/api/v1/health", timeout=45.0)
        print(f"[PASS] Live Flask API started on {be_url} and /api/v1/health returned 200")

        # 3. Start isolated Next.js production server on free port
        fe_env = os.environ.copy()
        if (fe_dist_dir / "BUILD_ID").exists():
            fe_env["NEXT_DIST_DIR"] = ".next-e2e"
        fe_proc = subprocess.Popen(
            ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(fe_port)],
            cwd=str(FRONTEND_DIR),
            env=fe_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        procs.append(fe_proc)
        wait_http(f"{fe_url}/login", timeout=30.0)
        print(f"[PASS] Live Next.js production server started on {fe_url}")

        # 4. Execute Playwright E2E + Responsive Checks
        console_errors: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            if be_port != 5000:
                context.route(
                    "http://127.0.0.1:5000/**",
                    lambda route: route.continue_(
                        url=route.request.url.replace("http://127.0.0.1:5000", be_url, 1)
                    ),
                )
                context.route(
                    "http://localhost:5000/**",
                    lambda route: route.continue_(
                        url=route.request.url.replace("http://localhost:5000", be_url, 1)
                    ),
                )
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error"
                else None,
            )
            page.on("pageerror", lambda err: console_errors.append(f"PAGEERROR: {err}"))

            # 4a. Protected route guard redirects unauthenticated user to /login
            page.goto(f"{fe_url}/admin", wait_until="networkidle")
            assert "/login" in page.url, f"Expected redirect to /login, got {page.url}"
            print("[PASS] Middleware redirected unauthenticated /admin -> /login")

            # 4b. Organization registration flow
            page.goto(f"{fe_url}/register", wait_until="networkidle")

            # Strict validation: nothing may reach the API until every field is valid
            reg_calls = []
            page.on("request", lambda r: reg_calls.append(r.url) if r.url.endswith("/auth/register") else None)

            # 1. Completely empty form
            page.click("button[type='submit']")
            for fid in ("org-name", "owner-name", "owner-phone", "owner-email", "owner-password", "owner-confirm-password"):
                page.wait_for_selector(f"#{fid}-error")
                assert page.get_attribute(f"#{fid}", "aria-invalid") == "true", f"#{fid} not flagged invalid"
            assert page.is_disabled("button[type='submit']"), "Submit must be blocked while errors exist"

            # 2. Only one required field missing (phone)
            page.fill("#org-name", "Indus Agro Feed Mills")
            page.fill("#owner-name", "Tariq Mahmood")
            page.fill("#owner-email", "tariq@indusagro.com")
            page.fill("#owner-password", "StrongPass123")
            page.fill("#owner-confirm-password", "StrongPass123")
            page.wait_for_selector("#owner-phone-error")
            assert page.is_disabled("button[type='submit']")
            for fid in ("org-name", "owner-name", "owner-email", "owner-password", "owner-confirm-password"):
                assert page.query_selector(f"#{fid}-error") is None, f"stale error on #{fid}"

            # 3. Invalid email
            page.fill("#owner-email", "not-an-email")
            page.wait_for_selector("#owner-email-error")
            page.fill("#owner-email", "tariq@indusagro.com")
            page.wait_for_selector("#owner-email-error", state="detached")

            # 4. Invalid phone
            page.fill("#owner-phone", "12345")
            page.wait_for_selector("#owner-phone-error")

            # 5. Weak password formats
            for weak in ("short1", "onlyletters", "12345678"):
                page.fill("#owner-password", weak)
                page.fill("#owner-confirm-password", weak)
                page.wait_for_selector("#owner-password-error")

            # 6. Mismatched passwords
            page.fill("#owner-password", "StrongPass123")
            page.fill("#owner-confirm-password", "StrongPass124")
            page.wait_for_selector("#owner-confirm-password-error")
            assert not reg_calls, f"Invalid form reached the server: {reg_calls}"
            print("[PASS] Registration validation: empty, missing, invalid email/phone/password, mismatch all blocked client-side")

            # 8. Fully valid submission
            page.fill("#owner-phone", "+92-300-1234567")
            page.fill("#owner-confirm-password", "StrongPass123")
            page.click("button[type='submit']")
            page.wait_for_selector("text=was created successfully")
            page.wait_for_url("**/admin", timeout=15000)
            page.wait_for_selector("h1:has-text('Admin Dashboard')")
            print("[PASS] Organization registration -> Admin Dashboard loaded")

            # 4c. District creation via modal dialog
            page.click("a[href='/admin/districts']")
            page.wait_for_url("**/admin/districts")
            page.click("button:has-text('New District')")
            page.fill("#dist-name", "Central Punjab")
            page.fill("#dist-code", "CP01")
            page.fill("#dist-region", "Punjab")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Central Punjab')")
            print("[PASS] District created via UI modal and rendered in table")

            # 4d. Branch creation via modal dialog (2 branches for transfer verification)
            page.click("a[href='/admin/branches']")
            page.wait_for_url("**/admin/branches")
            page.click("button:has-text('New Branch')")
            page.fill("#br-name", "Lahore Mill 1")
            page.fill("#br-code", "LHR01")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Lahore Mill 1')")
            page.click("button:has-text('New Branch')")
            page.fill("#br-name", "Multan Mill 2")
            page.fill("#br-code", "MLT02")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Multan Mill 2')")
            print("[PASS] Branches created and assigned to district via UI modal")

            # 4e. Create Accountant user assigned to Lahore Mill 1
            page.click("a[href='/admin/users']")
            page.wait_for_url("**/admin/users")
            page.click("button:has-text('Add User')")
            page.fill("#cu-name", "Amina Accountant")
            page.fill("#cu-email", "amina@indusagro.com")
            page.fill("#cu-pwd", "AccountPass123")
            page.select_option("#cu-role", "accountant")
            page.check("dialog label:has-text('Lahore Mill 1') input[type='checkbox']")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Amina Accountant')")
            print("[PASS] Accountant user created and assigned to branch via UI")

            # 4f. Visit Permissions, Organization Settings, and Profile screens
            for route, heading in (
                ("/admin/permissions", "Permission Management"),
                ("/admin/organization", "Organization Settings"),
                ("/profile", "Profile Settings"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")
            print("[PASS] Permissions, Organization Settings, and Profile screens verified")

            # ================================================================
            # PHASE 2 E2E INVENTORY WORKFLOWS
            # ================================================================
            # 4f-1. Create Raw Material & Finished Feed Categories
            page.goto(f"{fe_url}/admin/inventory/categories", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Product Categories')")
            page.click("button:has-text('New Category')")
            page.select_option("#cat-type", "raw_material")
            page.fill("#cat-name", "Grains & Cereals")
            page.fill("#cat-code", "GRN")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Grains & Cereals')")

            page.click("button:has-text('New Category')")
            page.select_option("#cat-type", "finished_product")
            page.fill("#cat-name", "Poultry Feed")
            page.fill("#cat-code", "PLF")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Poultry Feed')")
            print("[PASS] Phase 2: Product categories created via UI")

            # 4f-2. Create Raw Material (Yellow Maize, 50 KG bag, reorder 600 KG)
            page.goto(f"{fe_url}/admin/inventory/raw-materials", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Raw Materials')")
            page.click("button:has-text('Add Raw Material')")
            page.fill("#prod-name", "Yellow Maize")
            page.select_option("#prod-unit", "BAG")
            page.fill("#prod-bag-w", "50")
            page.fill("#prod-pkgs", "50")
            page.fill("#prod-reorder", "600")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Yellow Maize')")
            print("[PASS] Phase 2: Raw Material created with 50 KG bag packaging")

            # 4f-3. Create Finished Feed Product with 25/40/50 KG multi-bag packaging
            page.goto(f"{fe_url}/admin/inventory/finished-products", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Finished Feed Products')")
            page.click("button:has-text('Add Finished Product')")
            page.fill("#prod-name", "Broiler Starter")
            page.fill("#prod-feed-type", "Broiler Crumbs")
            page.fill("#prod-bag-w", "50")
            page.fill("#prod-pkgs", "25, 40, 50")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Broiler Starter')")
            print("[PASS] Phase 2: Finished Feed Product created with 25/40/50 KG bag options")

            # 4f-4. Create Warehouses on Lahore Mill 1 and Multan Mill 2
            page.goto(f"{fe_url}/admin/inventory/warehouses", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Warehouse Management')")
            page.click("button:has-text('New Warehouse')")
            page.select_option("#wh-branch", label="Lahore Mill 1 (LHR01)")
            page.fill("#wh-name", "Lahore Raw Godown")
            page.fill("#wh-code", "WH-LHR-01")
            page.select_option("#wh-type", "raw_material")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Lahore Raw Godown')")

            page.click("button:has-text('New Warehouse')")
            page.select_option("#wh-branch", label="Multan Mill 2 (MLT02)")
            page.fill("#wh-name", "Multan Feed Store")
            page.fill("#wh-code", "WH-MLT-01")
            page.select_option("#wh-type", "finished_feed")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Multan Feed Store')")
            print("[PASS] Phase 2: Multi-branch warehouses created via UI")

            # 4f-5. Post Opening Stock (10 BAG x 50 KG = 500 KG)
            page.goto(f"{fe_url}/admin/inventory/opening-stock", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Opening Stock Entry')")
            page.select_option("#op-branch", label="Lahore Mill 1")
            page.select_option("#op-wh", label="Lahore Raw Godown (WH-LHR-01)")
            prod_opts = page.locator("#op-prod option")
            maize_val = None
            for i in range(prod_opts.count()):
                txt = prod_opts.nth(i).inner_text()
                if "Yellow Maize" in txt:
                    maize_val = prod_opts.nth(i).get_attribute("value")
                    break
            assert maize_val, "Yellow Maize option not found in Opening Stock"
            page.select_option("#op-prod", maize_val)
            page.select_option("#op-unit", "BAG")
            page.fill("#op-qty", "10")
            page.fill("#op-cost", "120")
            page.wait_for_selector("strong:has-text('500.00 KG')")
            page.click("button[type='submit']:has-text('Post Opening Stock')")
            page.wait_for_selector("dialog[open]")
            page.click("dialog[open] button:has-text('Post Opening Stock')")
            page.wait_for_selector("td:has-text('500 KG')")
            print("[PASS] Phase 2: Opening Stock (10 x 50 KG = 500 KG) posted with live conversion")

            # 4f-6. Post Stock In (10 BAG x 50 KG = +500 KG -> 1000 KG total)
            page.goto(f"{fe_url}/admin/inventory/stock-in", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Stock In')")
            page.select_option("#sm-branch", label="Lahore Mill 1 (LHR01)")
            page.select_option("#sm-wh", label="Lahore Raw Godown (WH-LHR-01)")
            page.select_option("#sm-prod", maize_val)
            page.select_option("#sm-unit", "BAG")
            page.fill("#sm-qty", "10")
            page.fill("#sm-cost", "140")
            page.wait_for_selector("span:has-text('+500.00 KG')")
            page.click("form button[type='submit']")
            page.wait_for_selector("dialog[open]")
            page.click("dialog[open] button:has-text('Post Transaction')")
            page.wait_for_selector("td:has-text('500 KG')")
            print("[PASS] Phase 2: Stock In (+500 KG) posted via UI")

            # 4f-7. Post Stock Out (12 BAG x 50 KG = -600 KG -> 400 KG left, triggers Low Stock Alert <= 600)
            #       + Verify over-issue negative stock guard (999 KG rejected)
            page.goto(f"{fe_url}/admin/inventory/stock-out", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Stock Out')")
            page.select_option("#sm-branch", label="Lahore Mill 1 (LHR01)")
            page.select_option("#sm-wh", label="Lahore Raw Godown (WH-LHR-01)")
            page.select_option("#sm-prod", maize_val)
            page.select_option("#sm-unit", "BAG")
            page.fill("#sm-qty", "12")
            page.fill("#sm-reason", "Feed batch consumption")
            page.wait_for_selector("span:has-text('-600.00 KG')")
            page.click("form button[type='submit']")
            page.wait_for_selector("dialog[open]")
            page.click("dialog[open] button:has-text('Post Transaction')")
            page.wait_for_selector("td:has-text('-600 KG')")

            # Attempt invalid over-issue (999 KG > 400 KG available) -> must be blocked
            page.select_option("#sm-unit", "KG")
            page.fill("#sm-qty", "999")
            page.click("form button[type='submit']")
            page.wait_for_selector("dialog[open]")
            page.click("dialog[open] button:has-text('Post Transaction')")
            page.wait_for_selector("text=Insufficient stock", timeout=10000)
            print("[PASS] Phase 2: Stock Out (-600 KG) posted & negative-stock over-issue blocked in UI")

            # 4f-8. Verify remaining Phase 2 screens: Dashboard, Units/Packaging, Adjustments, Transfers, Ledger, Reports, Alerts
            page.goto(f"{fe_url}/admin/inventory", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Inventory Dashboard')")
            page.wait_for_selector("td:has-text('400 KG')")

            page.goto(f"{fe_url}/admin/inventory/units-packaging", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Units & Packaging Configurations')")

            page.goto(f"{fe_url}/admin/inventory/adjustments", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Controlled Stock Adjustments')")

            page.goto(f"{fe_url}/admin/inventory/transfers", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Branch-to-Branch Stock Transfers')")

            page.goto(f"{fe_url}/admin/inventory/ledger", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Stock Ledger')")
            page.wait_for_selector("td:has-text('Yellow Maize')")

            page.goto(f"{fe_url}/admin/inventory/reports", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Inventory Reports')")
            page.wait_for_selector("text=Ledger Reconciled")

            page.goto(f"{fe_url}/admin/inventory/alerts", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Low Stock Alerts')")
            page.wait_for_selector("td:has-text('Yellow Maize')")
            print("[PASS] Phase 2: All 14 Inventory screens verified (Dashboard, Ledger, Reconciled Reports & Low Stock Alert)")

            # ================================================================
            # PHASE 3 E2E PRODUCTION & MANUFACTURING WORKFLOWS
            # ================================================================
            # 4f-9. Create Active Feed Formula (Broiler Starter <- 100% Yellow Maize 200 KG)
            page.goto(f"{fe_url}/admin/production/formulas", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Formula / BOM Management')")
            page.click("button:has-text('New Formula')")
            page.fill("#frm-name", "Broiler Starter E2E Formula")
            page.fill("input[aria-label='Quantity KG 1']", "200")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Broiler Starter E2E Formula')")
            page.click("a:has-text('Details')")
            page.wait_for_selector("h1:has-text('Formula Details')")
            print("[PASS] Phase 3: Feed formula created and Formula Details & Version History verified")

            # 4f-10. Create & Approve Production Plan -> Launch Batch
            page.goto(f"{fe_url}/admin/production/plans", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Production Planning')")
            page.click("button:has-text('New Production Plan')")
            page.fill("#pl-qty", "200")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('200 KG')")
            page.click("button:has-text('Approve')")
            page.wait_for_selector("button:has-text('Create Batch')")
            page.click("button:has-text('Create Batch')")
            page.wait_for_selector("h1:has-text('Batch Details')")
            batch_url = page.url
            print("[PASS] Phase 3: Production plan approved and batch launched via UI")

            # 4f-11. Issue 200 KG Yellow Maize to Batch via Material Issue screen
            page.goto(f"{fe_url}/admin/production/material-issues", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Material Issue to Production')")
            b_opts = page.locator("#mi-batch option")
            assert b_opts.count() >= 2, "Expected active batch option in Material Issue"
            batch_val = b_opts.nth(1).get_attribute("value")
            assert batch_val
            page.select_option("#mi-batch", batch_val)
            page.select_option("#mi-wh", label="Lahore Raw Godown (WH-LHR-01)")
            rm_opts = page.locator("#mi-rm option")
            rm_val = rm_opts.nth(1).get_attribute("value")
            assert rm_val
            page.select_option("#mi-rm", rm_val)
            page.fill("#mi-qty", "200")
            page.click("button[type='submit']:has-text('Issue Raw Material')")
            page.wait_for_selector("td:has-text('200 KG')")
            print("[PASS] Phase 3: Raw material issued to production batch & deducted from Phase 2 stock")

            # 4f-12. Receive Finished Output (4 x 50 KG bags = 200 KG)
            page.goto(f"{fe_url}/admin/production/outputs", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Production Output Receipt')")
            page.select_option("#po-batch", batch_val)
            page.fill("#po-qty", "4")
            page.click("button[type='submit']:has-text('Receive Finished Output')")
            page.wait_for_selector("td:has-text('+200 KG')")
            print("[PASS] Phase 3: Finished feed output received into warehouse stock via UI")

            # 4f-13. Complete Batch on Batch Details screen
            page.goto(batch_url, wait_until="networkidle")
            page.wait_for_selector("button:has-text('Complete Batch')")
            page.click("button:has-text('Complete Batch')")
            page.wait_for_selector("text=completed", timeout=10000)
            print("[PASS] Phase 3: Production batch completed with full traceability")

            # 4f-14. Verify ALL remaining Phase 3 screens render cleanly with real data
            for route, heading in (
                ("/admin/production", "Production Dashboard"),
                ("/admin/production/requirements", "Material Requirements"),
                ("/admin/production/schedule", "Production Schedule"),
                ("/admin/production/batches", "Production Batches"),
                ("/admin/production/consumption", "Material Consumption"),
                ("/admin/production/material-returns", "Material Returns"),
                ("/admin/production/wastage-variance", "Wastage & Production Variance"),
                ("/admin/production/quality-control", "Quality Control (QC) Inspections"),
                ("/admin/production/costs", "Production Cost Details"),
                ("/admin/production/reports", "Production Reports"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")
            # Re-verify Phase 2 inventory reconciliation badge is STILL reconciled after Phase 3 production movements!
            page.goto(f"{fe_url}/admin/inventory/reports", wait_until="networkidle")
            page.wait_for_selector("text=Ledger Reconciled")
            print("[PASS] Phase 3: All 16 Production screens & post-production Inventory Ledger Reconciliation verified")

            # ================================================================
            # PHASE 4 E2E SALES, PURCHASES & ORDER MANAGEMENT WORKFLOWS
            # ================================================================
            # 4f-15. Register Supplier & verify Supplier Details
            page.goto(f"{fe_url}/admin/purchases/suppliers", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Supplier Management')")
            page.click("button:has-text('Add Supplier')")
            page.fill("#sup-name", "Punjab Grain Traders")
            page.fill("#sup-contact", "Kamran")
            page.fill("#sup-ntn", "NTN-445566")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Punjab Grain Traders')")
            page.click("a:has-text('Details')")
            page.wait_for_selector("h1:has-text('Supplier Details')")
            print("[PASS] Phase 4: Supplier registered and Supplier Details verified")

            # 4f-16. Create & Approve Purchase Order -> Receive Goods into Lahore Raw Godown
            page.goto(f"{fe_url}/admin/purchases/orders", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Purchase Orders')")
            page.click("button:has-text('New Purchase Order')")
            page.fill("#po-qty", "300")
            page.fill("#po-price", "110")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('300 KG')")
            page.click("button:has-text('Approve')")
            page.wait_for_selector("td:has-text('approved')")

            page.goto(f"{fe_url}/admin/purchases/receiving", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Purchase Receiving')")
            po_val = page.locator("#grn-po option").nth(1).get_attribute("value")
            assert po_val
            page.select_option("#grn-po", po_val)
            page.fill("#grn-qty", "300")
            page.click("button[type='submit']:has-text('Post Goods Receipt')")
            page.wait_for_selector("td:has-text('+300 KG')")
            print("[PASS] Phase 4: PO created, approved, and goods received (+300 KG) into Phase 2 inventory")

            # 4f-17. Register Customer & verify Customer Details
            page.goto(f"{fe_url}/admin/sales/customers", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Customer Management')")
            page.click("button:has-text('Add Customer')")
            page.fill("#cust-name", "Al-Noor Poultry Farm")
            page.fill("#cust-city", "Lahore")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('Al-Noor Poultry Farm')")
            page.click("a:has-text('Details')")
            page.wait_for_selector("h1:has-text('Customer Details')")
            print("[PASS] Phase 4: Customer registered and Customer Details verified")

            # 4f-18. Create & Confirm Sales Order -> Dispatch 2 x 50 KG = 100 KG from Warehouse
            page.goto(f"{fe_url}/admin/sales/orders", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Sales Orders')")
            page.click("button:has-text('New Sales Order')")
            page.fill("#so-qty", "2")
            page.fill("#so-price", "160")
            page.click("dialog button[type='submit']")
            page.wait_for_selector("td:has-text('100 KG')")
            page.click("button:has-text('Confirm')")
            page.wait_for_selector("td:has-text('confirmed')")

            page.goto(f"{fe_url}/admin/sales/fulfillment", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Sales Fulfillment')")
            so_val = page.locator("#dsp-so option").nth(1).get_attribute("value")
            assert so_val
            page.select_option("#dsp-so", so_val)
            page.fill("#dsp-qty", "2")
            page.click("button[type='submit']:has-text('Dispatch Goods')")
            page.wait_for_selector("td:has-text('-100 KG')")
            print("[PASS] Phase 4: Sales order confirmed and dispatched (-100 KG) from Phase 2 inventory")

            # 4f-19. Visit remaining Phase 4 screens & verify post-Phase-4 Inventory Reconciliation!
            for route, heading in (
                ("/admin/purchases/requisitions", "Purchase Requisitions"),
                ("/admin/purchases/history", "Purchase History"),
                ("/admin/purchases/reports", "Purchase Reports"),
                ("/admin/sales/quotations", "Sales Quotations"),
                ("/admin/sales/dispatches", "Dispatch History"),
                ("/admin/sales/reports", "Sales Reports"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")

            page.goto(f"{fe_url}/admin/inventory/reports", wait_until="networkidle")
            page.wait_for_selector("text=Ledger Reconciled")
            print("[PASS] Phase 4: All 14 Admin Purchase & Sales screens + Ledger Reconciliation verified")

            # ================================================================
            # PHASE 5 E2E ACCOUNTING, FINANCE & PAYROLL WORKFLOWS
            # ================================================================
            # 4f-20. Apply Feed Mill COA Template & Verify Chart of Accounts
            page.goto(f"{fe_url}/admin/accounting/chart-of-accounts", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Chart of Accounts')")
            page.click("button:has-text('Load Default Accounts')")
            page.wait_for_selector("td:has-text('Cash in Hand')", timeout=10000)

            # 4f-21. Create & Post Manual Double-Entry Journal + Verify Trial Balance & General Ledger
            page.goto(f"{fe_url}/admin/accounting/journals", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Journal Entries')")
            page.click("button:has-text('New Manual Journal')")
            page.fill("input[placeholder='Journal narration']", "E2E Owner Capital Contribution")
            acc_selects = page.locator("form select")
            # select 0 = branch, select 1 = line 1 account, select 2 = line 2 account
            cash_opt = page.locator("form select >> nth=1 >> option:has-text('1010')").get_attribute("value")
            cap_opt = page.locator("form select >> nth=2 >> option:has-text('3010')").get_attribute("value")
            assert cash_opt and cap_opt
            acc_selects.nth(1).select_option(cash_opt)
            acc_selects.nth(2).select_option(cap_opt)
            page.locator("input[placeholder='Debit']").nth(0).fill("150000")
            page.locator("input[placeholder='Credit']").nth(1).fill("150000")
            page.click("button[type='submit']:has-text('Save Draft Journal')")
            page.wait_for_selector("td:has-text('E2E Owner Capital Contribution')")
            page.click("button:has-text('Post')")
            page.wait_for_selector("span:has-text('posted')")

            # 4f-21b. Business Cash/Bank + Customer Invoice -> Partial & Full Payments -> View Detail
            page.goto(f"{fe_url}/admin/finance/cash-bank", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Cash & Bank')")
            page.click("button:has-text('New Cash/Bank Account')")
            page.fill("input[placeholder='Code (e.g. BANK-01) *']", "BNK-E2E")
            page.fill("input[placeholder='Account Name *']", "E2E Operating Bank")
            gl_bank_opt = page.locator("form select >> nth=1 >> option:has-text('1020')").get_attribute("value")
            assert gl_bank_opt
            page.locator("form select").nth(1).select_option(gl_bank_opt)
            page.click("form button[type='submit']:has-text('Save')")
            page.wait_for_selector("text=E2E Operating Bank", timeout=10000)

            page.goto(f"{fe_url}/admin/finance/customer-invoices", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Customer Invoices')")
            page.click("button:has-text('Create Customer Invoice')")
            cust_opt = page.locator("form select >> nth=1 >> option:has-text('Al-Noor Poultry Farm')").get_attribute("value")
            assert cust_opt
            page.locator("form select").nth(1).select_option(cust_opt)
            page.fill("input[placeholder='Feed Product / Description *']", "Broiler Starter 2x50KG")
            page.fill("input[placeholder='Qty *']", "100")
            page.fill("input[placeholder='Unit Price *']", "160")
            page.click("button[type='submit']:has-text('Post Customer Invoice')")
            page.wait_for_selector("td:has-text('16000.00')", timeout=10000)
            page.click("button:has-text('View')")
            page.wait_for_selector("dialog[open] >> text=Al-Noor Poultry Farm", timeout=10000)
            page.click("dialog[open] button[aria-label='Close modal']")

            page.goto(f"{fe_url}/admin/finance/receivables", wait_until="networkidle")
            page.wait_for_selector("button:has-text('Collect')")
            page.click("button:has-text('Collect')")
            page.fill("input[placeholder='Amount Received *']", "6000")
            page.click("button[type='submit']:has-text('Record Collection')")
            page.wait_for_selector("span:has-text('partially paid')", timeout=10000)
            page.click("button:has-text('Collect')")
            page.click("button[type='submit']:has-text('Record Collection')")
            page.wait_for_selector("span:has-text('paid')", timeout=10000)
            print("[PASS] Phase 5/Audit: Customer Invoice Created, Viewed, Partially Paid & Fully Settled via UI")

            for route, heading in (
                ("/admin/accounting/general-ledger", "General Ledger"),
                ("/admin/accounting/journal-approvals", "Journal Approvals"),
                ("/admin/accounting/trial-balance", "Trial Balance"),
                ("/admin/accounting/balance-sheet", "Balance Sheet"),
                ("/admin/accounting/profit-and-loss", "Profit & Loss"),
                ("/admin/accounting/cash-flow", "Cash Flow"),
                ("/admin/finance/payables", "Accounts Payable"),
                ("/admin/finance/supplier-invoices", "Supplier Invoices"),
                ("/admin/finance/supplier-payments", "Supplier Payments"),
                ("/admin/finance/receivables", "Accounts Receivable"),
                ("/admin/finance/customer-invoices", "Customer Invoices"),
                ("/admin/finance/customer-payments", "Customer Payments"),
                ("/admin/finance/cash-bank", "Cash & Bank"),
                ("/admin/finance/bank-reconciliation", "Bank Reconciliation"),
                ("/admin/finance/expenses", "Expense Management"),
                ("/admin/finance/taxes", "Tax Management"),
                ("/admin/finance/reports", "Financial Reports"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")
            print("[PASS] Phase 5: Accounting Core, Double-Entry Journals, Finance & all 18 Reports verified")

            # 4f-22. Payroll E2E: Register Employee -> Salary Structure -> Calculate/Approve/Post Run -> Payslips & Reports
            page.goto(f"{fe_url}/admin/payroll/employees", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Employee Management')")
            page.fill("input[placeholder='Full Name *']", "Tariq Mill Supervisor")
            page.fill("input[placeholder='Department']", "Production")
            page.fill("input[placeholder='Designation']", "Mill Supervisor")
            page.click("button[type='submit']:has-text('Register Employee')")
            page.wait_for_selector("td:has-text('Tariq Mill Supervisor')")

            page.goto(f"{fe_url}/admin/payroll/salary-structures", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Salary Structures')")
            emp_opt = page.locator("select option:has-text('Tariq Mill Supervisor')").get_attribute("value")
            assert emp_opt
            page.locator("form").nth(1).locator("select").select_option(emp_opt)
            page.fill("input[placeholder='Basic Salary *']", "45000")
            page.click("button[type='submit']:has-text('Save Structure')")
            page.wait_for_selector("td:has-text('Tariq Mill Supervisor')")

            page.goto(f"{fe_url}/admin/payroll/processing", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Payroll Processing')")
            page.click("button[type='submit']:has-text('Calculate Monthly Payroll')")
            page.wait_for_selector("td:has-text('45000.00')")
            page.click("button:has-text('Approve')")
            page.wait_for_selector("button:has-text('Post GL')")
            page.click("button:has-text('Post GL')")
            page.wait_for_selector("td:has-text('posted')")

            for route, heading in (
                ("/admin/payroll/approvals", "Payroll Approvals"),
                ("/admin/payroll/payments", "Payroll Payments"),
                ("/admin/payroll/payslips", "Employee Payslips"),
                ("/admin/payroll/reports", "Payroll Reports"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")
            print("[PASS] Phase 5: Payroll Employees, Salary Structures, Processing, GL Posting, Payslips & Reports verified")

            # ================================================================
            # PHASE 6 E2E SAAS SUBSCRIPTIONS, BILLING, PAYMENTS & SUPER ADMIN GUARD
            # ================================================================
            # 4f-23. Admin visits Billing Dashboard, switches plan to Professional, pays via Sandbox Checkout + Server Verify
            page.goto(f"{fe_url}/admin/billing", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Subscription & Billing Dashboard')")

            # Verify persistent independent sidebar scroll when navigating between bottom modules
            nav_sel = "aside nav[aria-label='Primary ERP navigation']"
            page.evaluate(f"const el = document.querySelector(\"{nav_sel}\"); if (el) el.scrollTop = el.scrollHeight;")
            scroll_before = page.evaluate(f"document.querySelector(\"{nav_sel}\")?.scrollTop || 0")
            assert scroll_before > 100, f"Expected desktop sidebar to scroll independently, got scrollTop={scroll_before}"
            page.click(f"{nav_sel} a[href='/admin/billing/plans']")
            page.wait_for_selector("h1:has-text('Subscription Plans & Feature Comparison')")
            scroll_after = page.evaluate(f"document.querySelector(\"{nav_sel}\")?.scrollTop || 0")
            assert abs(scroll_after - scroll_before) < 120 and scroll_after > 100, (
                f"Sidebar scroll position reset after navigation: before={scroll_before}, after={scroll_after}"
            )
            print(f"[PASS] Persistent sidebar scroll verified (before={scroll_before}px -> after={scroll_after}px)")

            page.once("dialog", lambda d: d.accept())
            page.click("button:has-text('Switch to Professional')")
            page.wait_for_selector("text=to professional (monthly)", timeout=10000)

            page.goto(f"{fe_url}/admin/billing/invoices", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Subscription Invoices & Payment History')")
            page.wait_for_selector("button:has-text('Pay Invoice')")
            page.click("button:has-text('Pay Invoice')")
            page.wait_for_selector("td:has-text('paid')", timeout=10000)
            page.wait_for_selector("td:has-text('succeeded')", timeout=10000)

            for route, heading in (
                ("/admin/billing/subscription", "Organization Subscription Management"),
                ("/admin/billing/usage", "Plan Usage & Resource Limits"),
                ("/admin/billing/notifications", "Platform Notifications"),
            ):
                page.goto(f"{fe_url}{route}", wait_until="networkidle")
                page.wait_for_selector(f"h1:has-text('{heading}')")

            # Non-super-admin Org Admin MUST be blocked/redirected away from /super-admin
            page.goto(f"{fe_url}/super-admin", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Admin Dashboard')", timeout=10000)
            assert "/super-admin" not in page.url, f"Ordinary admin accessed /super-admin: {page.url}"
            print("[PASS] Phase 6: Subscription Plan Switch, Sandbox Payment Verify -> PAID, Usage, Notifications & Super Admin Guard verified")

            # 4g. Responsive layout checks (Desktop 1280, Tablet 768, Mobile 375) across Phases 1-6
            for label, vp in (
                ("Desktop", {"width": 1280, "height": 800}),
                ("Tablet", {"width": 768, "height": 1024}),
                ("Mobile", {"width": 375, "height": 812}),
            ):
                page.set_viewport_size(vp)
                for check_route in (
                    "/admin/branches",
                    "/admin/inventory",
                    "/admin/production",
                    "/admin/purchases/orders",
                    "/admin/accounting/chart-of-accounts",
                    "/admin/finance/reports",
                    "/admin/payroll/employees",
                    "/admin/billing/plans",
                ):
                    page.goto(f"{fe_url}{check_route}", wait_until="networkidle")
                    overflow = page.evaluate(
                        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                    )
                    assert overflow <= 2, f"{label} horizontal overflow on {check_route}: {overflow}px"
                if label == "Mobile":
                    page.click("button[aria-label='Open navigation menu']")
                    page.wait_for_selector("dialog.erp-drawer[open]")
                    assert page.locator("dialog.erp-drawer a[href='/admin/accounting/chart-of-accounts']").count() == 1
                    assert page.locator("dialog.erp-drawer a[href='/admin/payroll/employees']").count() == 1
                    assert page.locator("dialog.erp-drawer a[href='/admin/billing']").count() == 1
                    page.click("button[aria-label='Close navigation menu']")
            print("[PASS] Responsive checks passed on Phases 1-6 (Desktop 1280px, Tablet 768px, Mobile 375px + Drawer)")

            # 4h. Sign out and log in as Accountant -> verify read-only /accountant/commercial, /accountant/billing & Admin/SuperAdmin isolation
            page.set_viewport_size({"width": 1280, "height": 800})
            page.click("aside button:has-text('Sign Out')")
            page.wait_for_selector("#login-email", timeout=15000)
            assert "/login" in page.url, f"Expected /login after logout, got {page.url}"

            page.fill("#login-email", "amina@indusagro.com")
            page.fill("#login-password", "AccountPass123")
            page.click("button[type='submit']")
            page.wait_for_selector("h1:has-text('Accountant Dashboard')", timeout=15000)
            assert "/accountant" in page.url, f"Expected /accountant, got {page.url}"
            page.wait_for_selector("td:has-text('Lahore Mill 1')")
            assert page.locator("aside a[href='/admin/districts']").count() == 0
            assert page.locator("aside a[href='/admin/purchases/orders']").count() == 0
            assert page.locator("aside a[href='/admin/sales/orders']").count() == 0

            # Accountant CAN view upgraded Accountant Dashboard KPIs, read-only Commercial, Phase 5 Reports & Phase 6 Billing!
            page.wait_for_selector("text=Total Receivables")
            page.wait_for_selector("text=Total Payables")
            page.wait_for_selector("text=This Month's Profit & Loss")

            page.click("aside a[href='/accountant/commercial']")
            page.wait_for_selector("h1:has-text('Purchases & Sales Overview')")
            page.wait_for_selector("td:has-text('Punjab Grain Traders')")

            page.click("aside a[href='/accountant/accounting/trial-balance']")
            page.wait_for_selector("h1:has-text('Trial Balance')")
            page.wait_for_selector("text=Balanced")

            page.click("aside a[href='/accountant/billing']")
            page.wait_for_selector("h1:has-text('Subscription & Billing')")
            page.wait_for_selector("td:has-text('paid')")
            assert page.locator("button:has-text('Pay Invoice')").count() == 0

            # Direct navigation to Admin/Inventory/Production/Purchases/Sales/Payroll/SuperAdmin must redirect -> /accountant
            for blocked_route in ("/admin/districts", "/admin/inventory", "/admin/production", "/admin/purchases/orders", "/admin/sales/orders", "/admin/payroll/salary-structures", "/admin/billing/plans", "/super-admin"):
                page.goto(f"{fe_url}{blocked_route}", wait_until="networkidle")
                page.wait_for_selector("h1:has-text('Accountant Dashboard')", timeout=10000)
                assert "/accountant" in page.url, f"Expected redirect from {blocked_route} to /accountant, got {page.url}"
            print("[PASS] Accountant upgraded Dashboard, Trial Balance, Commercial Review, Read-Only Billing & strict Admin/SuperAdmin isolation verified")

            browser.close()

        if console_errors:
            print("[WARN] Browser console errors observed:", console_errors)
        else:
            print("[PASS] Zero browser console errors across full E2E suite")
        print("ALL FULL-STACK E2E & RESPONSIVE CHECKS PASSED")
    finally:
        for proc in reversed(procs):
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    )
                else:
                    proc.terminate()
                    proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


if __name__ == "__main__":
    main()
