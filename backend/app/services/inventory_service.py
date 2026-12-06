from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.entities import Branch, Organization
from app.models.inventory import (
    InventoryAlert,
    InventoryBalance,
    InventoryProduct,
    ProductPackaging,
    StockTransaction,
    StockTransactionItem,
    Warehouse,
)
from app.security.rbac import AuthContext

QUANT = Decimal("0.0001")
ZERO = Decimal("0.0000")


class InventoryError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ConversionResult:
    input_unit: str
    input_quantity: Decimal
    quantity_kg: Decimal
    bag_quantity: Decimal | None
    packaging_id: UUID | None
    packaging_label: str | None
    kg_per_bag: Decimal | None


def q4(val: Decimal | int | str | float) -> Decimal:
    return Decimal(str(val)).quantize(QUANT, rounding=ROUND_HALF_UP)


def ensure_branch_authorized(ctx: AuthContext, branch_id: UUID) -> Branch:
    if ctx.scope_level == "branch" and branch_id not in ctx.branch_ids:
        raise InventoryError(
            "BRANCH_SCOPE_FORBIDDEN",
            "You are not authorized to access this branch.",
            403,
        )
    branch = db.session.execute(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if branch is None:
        raise InventoryError("BRANCH_NOT_FOUND", "Branch not found in your organization.", 404)
    if not ctx.can_access_branch(branch):
        raise InventoryError(
            "BRANCH_SCOPE_FORBIDDEN",
            "You are not authorized to access this branch.",
            403,
        )
    return branch


def ensure_warehouse_authorized(
    ctx: AuthContext,
    warehouse_id: UUID,
    expected_branch_id: UUID | None = None,
    *,
    require_active: bool = True,
    require_branch_auth: bool = True,
) -> Warehouse:
    wh = db.session.execute(
        select(Warehouse).where(
            Warehouse.id == warehouse_id,
            Warehouse.organization_id == ctx.organization_id,
        )
    ).scalar_one_or_none()
    if wh is None:
        raise InventoryError(
            "WAREHOUSE_NOT_FOUND", "Warehouse not found in your organization.", 404
        )
    if expected_branch_id is not None and wh.branch_id != expected_branch_id:
        raise InventoryError(
            "WAREHOUSE_BRANCH_MISMATCH",
            "Selected warehouse does not belong to the specified branch.",
            400,
        )
    if require_branch_auth:
        ensure_branch_authorized(ctx, wh.branch_id)
    if require_active and not wh.is_active:
        raise InventoryError("WAREHOUSE_INACTIVE", "Warehouse is deactivated.", 400)
    return wh


def get_organization_allow_negative(org_id: UUID) -> bool:
    org = db.session.execute(
        select(Organization).where(Organization.id == org_id)
    ).scalar_one()
    return bool((org.settings or {}).get("allow_negative_inventory", False))


def resolve_product(org_id: UUID, product_id: UUID, require_active: bool = True) -> InventoryProduct:
    prod = db.session.execute(
        select(InventoryProduct).where(
            InventoryProduct.id == product_id,
            InventoryProduct.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if prod is None:
        raise InventoryError("PRODUCT_NOT_FOUND", "Product not found in your organization.", 404)
    if require_active and not prod.is_active:
        raise InventoryError("PRODUCT_INACTIVE", "Product is deactivated.", 400)
    return prod


def convert_quantity(
    org_id: UUID,
    product: InventoryProduct,
    input_unit: str,
    input_quantity: Decimal,
    packaging_id: UUID | None = None,
) -> ConversionResult:
    qty = q4(input_quantity)
    if qty <= ZERO:
        raise InventoryError("INVALID_QUANTITY", "Quantity must be greater than zero.", 400)

    if input_unit == "BAG":
        pkg: ProductPackaging | None = None
        if packaging_id is not None:
            pkg = db.session.execute(
                select(ProductPackaging).where(
                    ProductPackaging.id == packaging_id,
                    ProductPackaging.organization_id == org_id,
                    ProductPackaging.product_id == product.id,
                    ProductPackaging.is_active.is_(True),
                )
            ).scalar_one_or_none()
            if pkg is None:
                raise InventoryError(
                    "INVALID_PACKAGING",
                    "Selected packaging does not belong to this product or is inactive.",
                    400,
                )
        else:
            pkg = db.session.execute(
                select(ProductPackaging)
                .where(
                    ProductPackaging.organization_id == org_id,
                    ProductPackaging.product_id == product.id,
                    ProductPackaging.is_active.is_(True),
                )
                .order_by(ProductPackaging.is_default.desc(), ProductPackaging.created_at.asc())
                .limit(1)
            ).scalar_one_or_none()
            if pkg is None:
                raise InventoryError(
                    "PACKAGING_REQUIRED",
                    f"No active bag packaging is configured for '{product.name}'. Configure packaging or use KG.",
                    400,
                )

        kg_per_bag = q4(pkg.kg_per_bag)
        if kg_per_bag <= ZERO:
            raise InventoryError("INVALID_PACKAGING", "Configured bag weight must be positive.", 400)
        total_kg = q4(qty * kg_per_bag)
        return ConversionResult(
            input_unit="BAG",
            input_quantity=qty,
            quantity_kg=total_kg,
            bag_quantity=qty,
            packaging_id=pkg.id,
            packaging_label=pkg.label,
            kg_per_bag=kg_per_bag,
        )

    if input_unit == "KG":
        if packaging_id is not None:
            raise InventoryError(
                "UNEXPECTED_PACKAGING",
                "packaging_id must not be specified when input_unit is KG.",
                400,
            )
        if not product.allow_loose_kg:
            raise InventoryError(
                "LOOSE_KG_DISABLED",
                f"Product '{product.name}' does not allow loose KG transactions; use configured bag packaging.",
                400,
            )
        return ConversionResult(
            input_unit="KG",
            input_quantity=qty,
            quantity_kg=qty,
            bag_quantity=None,
            packaging_id=None,
            packaging_label=None,
            kg_per_bag=None,
        )

    raise InventoryError("INVALID_UNIT", "Supported units are KG and BAG.", 400)


def lock_or_create_balance(
    org_id: UUID, branch_id: UUID, warehouse_id: UUID, product_id: UUID
) -> InventoryBalance:
    """Locks the authoritative balance row FOR UPDATE inside the active DB transaction."""
    bal = db.session.execute(
        select(InventoryBalance)
        .where(
            InventoryBalance.organization_id == org_id,
            InventoryBalance.warehouse_id == warehouse_id,
            InventoryBalance.product_id == product_id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if bal is not None:
        return bal

    nested = db.session.begin_nested()
    try:
        bal = InventoryBalance(
            organization_id=org_id,
            branch_id=branch_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            available_kg=ZERO,
            loose_kg=ZERO,
            physical_bag_count=ZERO,
            packaging_breakdown={},
            in_transit_out_kg=ZERO,
        )
        db.session.add(bal)
        db.session.flush()
        nested.commit()
    except IntegrityError:
        nested.rollback()

    return db.session.execute(
        select(InventoryBalance)
        .where(
            InventoryBalance.organization_id == org_id,
            InventoryBalance.warehouse_id == warehouse_id,
            InventoryBalance.product_id == product_id,
        )
        .with_for_update()
    ).scalar_one()


def sync_low_stock_alert(
    org_id: UUID,
    branch_id: UUID,
    warehouse_id: UUID,
    product: InventoryProduct,
    current_available_kg: Decimal,
) -> None:
    reorder = q4(product.reorder_level_kg or ZERO)
    now = datetime.now(timezone.utc)

    existing = db.session.execute(
        select(InventoryAlert).where(
            InventoryAlert.organization_id == org_id,
            InventoryAlert.warehouse_id == warehouse_id,
            InventoryAlert.product_id == product.id,
            InventoryAlert.status.in_(("active", "acknowledged")),
        )
    ).scalar_one_or_none()

    if reorder > ZERO and current_available_kg < reorder:
        shortage = q4(reorder - current_available_kg)
        alert_type = "out_of_stock" if current_available_kg <= ZERO else "low_stock"
        if existing is not None:
            existing.alert_type = alert_type
            existing.current_stock_kg = current_available_kg
            existing.reorder_level_kg = reorder
            existing.shortage_kg = shortage
        else:
            db.session.add(
                InventoryAlert(
                    organization_id=org_id,
                    branch_id=branch_id,
                    warehouse_id=warehouse_id,
                    product_id=product.id,
                    alert_type=alert_type,
                    status="active",
                    current_stock_kg=current_available_kg,
                    reorder_level_kg=reorder,
                    shortage_kg=shortage,
                )
            )
    elif existing is not None:
        existing.status = "resolved"
        existing.current_stock_kg = current_available_kg
        existing.shortage_kg = ZERO
        existing.resolved_at = now


def apply_stock_movement(
    *,
    balance: InventoryBalance,
    product: InventoryProduct,
    signed_kg: Decimal,
    conv: ConversionResult,
    allow_negative: bool,
    unit_cost_per_kg: Decimal | None = None,
) -> Decimal:
    """Applies a verified stock movement to a locked InventoryBalance row.

    Maintains strict invariant:
      available_kg == loose_kg + sum(packaging_breakdown[*].total_kg)
    """
    current_avail = q4(balance.available_kg or ZERO)
    current_loose = q4(balance.loose_kg or ZERO)
    delta_kg = q4(signed_kg)
    new_avail = q4(current_avail + delta_kg)

    if not allow_negative and new_avail < ZERO:
        raise InventoryError(
            "INSUFFICIENT_STOCK",
            f"Insufficient stock for '{product.name}'. Available: {current_avail} KG, requested outflow: {abs(delta_kg)} KG.",
            400,
        )

    # Deep copy JSONB breakdown so SQLAlchemy tracks mutation cleanly
    breakdown: dict[str, dict] = {
        k: dict(v) for k, v in (balance.packaging_breakdown or {}).items()
    }

    if conv.packaging_id is not None and conv.kg_per_bag is not None and conv.bag_quantity is not None:
        pid = str(conv.packaging_id)
        entry = breakdown.get(
            pid,
            {
                "label": conv.packaging_label or f"{conv.kg_per_bag} KG Bag",
                "kg_per_bag": str(conv.kg_per_bag),
                "bags": "0.0000",
                "total_kg": "0.0000",
            },
        )
        cur_bags = q4(entry["bags"])
        cur_pkg_kg = q4(entry["total_kg"])

        if delta_kg > ZERO:
            new_bags = q4(cur_bags + conv.bag_quantity)
            new_pkg_kg = q4(cur_pkg_kg + delta_kg)
            entry["bags"] = str(new_bags)
            entry["total_kg"] = str(new_pkg_kg)
            breakdown[pid] = entry
        else:
            out_kg = abs(delta_kg)
            if cur_pkg_kg >= out_kg:
                new_bags = q4(cur_bags - conv.bag_quantity)
                new_pkg_kg = q4(cur_pkg_kg - out_kg)
                if new_pkg_kg == ZERO:
                    breakdown.pop(pid, None)
                else:
                    entry["bags"] = str(new_bags)
                    entry["total_kg"] = str(new_pkg_kg)
                    breakdown[pid] = entry
            else:
                # Consume available bags of this packaging, then deduct remainder from loose KG
                remainder_kg = q4(out_kg - cur_pkg_kg)
                breakdown.pop(pid, None)
                current_loose = q4(current_loose - remainder_kg)
    else:
        # Loose KG movement
        if delta_kg > ZERO:
            current_loose = q4(current_loose + delta_kg)
        else:
            out_kg = abs(delta_kg)
            if current_loose >= out_kg:
                current_loose = q4(current_loose - out_kg)
            else:
                remainder = q4(out_kg - max(ZERO, current_loose))
                current_loose = min(ZERO, current_loose)
                # Unpack from existing packaged buckets deterministically if needed
                for pid in list(breakdown.keys()):
                    if remainder <= ZERO:
                        break
                    entry = breakdown[pid]
                    pkg_kg = q4(entry["total_kg"])
                    kpb = q4(entry["kg_per_bag"])
                    take = min(pkg_kg, remainder)
                    left_kg = q4(pkg_kg - take)
                    remainder = q4(remainder - take)
                    if left_kg <= ZERO:
                        breakdown.pop(pid, None)
                    else:
                        entry["total_kg"] = str(left_kg)
                        entry["bags"] = str(q4(left_kg / kpb))
                        breakdown[pid] = entry
                if remainder > ZERO:
                    current_loose = q4(current_loose - remainder)

    # Recompute physical bag count from remaining packaged buckets
    total_bags = ZERO
    total_pkg_kg = ZERO
    for entry in breakdown.values():
        total_bags = q4(total_bags + q4(entry["bags"]))
        total_pkg_kg = q4(total_pkg_kg + q4(entry["total_kg"]))

    # Ensure exact reconciliation: available_kg == total_pkg_kg + loose_kg
    current_loose = q4(new_avail - total_pkg_kg)

    # Update weighted average cost ONLY when verified cost is supplied on inflows
    if delta_kg > ZERO and unit_cost_per_kg is not None:
        in_cost = q4(unit_cost_per_kg)
        if balance.weighted_avg_cost_per_kg is None or current_avail <= ZERO:
            balance.weighted_avg_cost_per_kg = in_cost
        else:
            old_wac = q4(balance.weighted_avg_cost_per_kg)
            total_value = (current_avail * old_wac) + (delta_kg * in_cost)
            balance.weighted_avg_cost_per_kg = q4(total_value / new_avail)

    balance.available_kg = new_avail
    balance.loose_kg = current_loose
    balance.physical_bag_count = total_bags
    balance.packaging_breakdown = breakdown
    balance.last_transaction_at = datetime.now(timezone.utc)

    sync_low_stock_alert(
        balance.organization_id,
        balance.branch_id,
        balance.warehouse_id,
        product,
        new_avail,
    )
    return new_avail


def reconcile_warehouse_product(
    org_id: UUID, warehouse_id: UUID, product_id: UUID
) -> dict:
    """Reconciles InventoryBalance.available_kg against sum of posted StockTransactionItems."""
    ledger_sum = db.session.execute(
        select(func.coalesce(func.sum(StockTransactionItem.signed_quantity_kg), 0))
        .join(
            StockTransaction,
            (StockTransaction.id == StockTransactionItem.transaction_id)
            & (StockTransaction.organization_id == StockTransactionItem.organization_id),
        )
        .where(
            StockTransactionItem.organization_id == org_id,
            StockTransactionItem.warehouse_id == warehouse_id,
            StockTransactionItem.product_id == product_id,
            StockTransaction.status == "posted",
        )
    ).scalar_one()

    bal = db.session.execute(
        select(InventoryBalance).where(
            InventoryBalance.organization_id == org_id,
            InventoryBalance.warehouse_id == warehouse_id,
            InventoryBalance.product_id == product_id,
        )
    ).scalar_one_or_none()

    balance_kg = q4(bal.available_kg) if bal else ZERO
    ledger_kg = q4(ledger_sum)
    diff_kg = q4(balance_kg - ledger_kg)
    return {
        "warehouse_id": str(warehouse_id),
        "product_id": str(product_id),
        "balance_kg": str(balance_kg),
        "ledger_sum_kg": str(ledger_kg),
        "difference_kg": str(diff_kg),
        "reconciled": diff_kg == ZERO,
    }
