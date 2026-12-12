import type { Branch } from "@/lib/types";
import type { Warehouse } from "@/lib/inventory-types";

function norm(val: string | null | undefined): string {
  return (val ?? "").trim().toLowerCase();
}

/**
 * Checks whether an active warehouse belongs to the selected branch by matching
 * normalized `branch_id` OR `branch_code` against either the raw selection key
 * or the resolved Branch object.
 */
export function warehouseMatchesBranch(
  warehouse: Warehouse,
  selectedBranchKey: string,
  branches: Branch[]
): boolean {
  if (warehouse.is_active === false) return false;
  const key = norm(selectedBranchKey);
  if (!key) return false;

  const selectedBranch = branches.find(
    (b) => norm(b.id) === key || (b.code && norm(b.code) === key)
  );

  const whBranchId = norm(warehouse.branch_id);
  const whBranchCode = norm(warehouse.branch_code);

  if (whBranchId && (whBranchId === key || (selectedBranch && whBranchId === norm(selectedBranch.id)))) {
    return true;
  }

  if (whBranchCode && (whBranchCode === key || (selectedBranch?.code && whBranchCode === norm(selectedBranch.code)))) {
    return true;
  }

  return false;
}

/**
 * Filters active warehouses for the selected branch (`branch_id` / `branch_code`),
 * deduplicated by warehouse `id`.
 */
export function filterActiveWarehousesForBranch(
  warehouses: Warehouse[],
  selectedBranchKey: string,
  branches: Branch[]
): Warehouse[] {
  const seen = new Set<string>();
  const matched: Warehouse[] = [];
  for (const w of warehouses) {
    if (!w || !w.id || seen.has(w.id)) continue;
    if (warehouseMatchesBranch(w, selectedBranchKey, branches)) {
      seen.add(w.id);
      matched.push(w);
    }
  }
  return matched;
}

/**
 * Merges incoming branch-fetched warehouses into an existing warehouse array
 * without discarding cached warehouses from other branches.
 */
export function mergeWarehouses(existing: Warehouse[], incoming: Warehouse[]): Warehouse[] {
  const map = new Map<string, Warehouse>();
  for (const w of existing) {
    if (w?.id) map.set(w.id, w);
  }
  for (const w of incoming) {
    if (w?.id) map.set(w.id, w);
  }
  return Array.from(map.values());
}

/**
 * Derives lightweight Branch entries from warehouse records as a fallback when
 * a user has inventory permissions but lacks `branch.read`.
 */
export function deriveBranchesFromWarehouses(warehouses: Warehouse[]): Branch[] {
  const map = new Map<string, Branch>();
  for (const w of warehouses) {
    if (!w?.branch_id || map.has(w.branch_id)) continue;
    map.set(w.branch_id, {
      id: w.branch_id,
      organization_id: "",
      district_id: "",
      name: w.branch_name || w.branch_code || w.branch_id,
      code: w.branch_code || "",
      address: null,
      phone: null,
      email: null,
      branch_type: "mill_branch",
      is_active: true,
      created_at: null,
    });
  }
  return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
}

/**
 * Picks the best initial active branch ID:
 * 1. User's primary assigned branch (if active)
 * 2. First active branch that has at least one active warehouse
 * 3. First active branch
 */
export function pickDefaultBranchId(
  branches: Branch[],
  warehouses: Warehouse[],
  preferredBranchId?: string | null
): string {
  const active = branches.filter((b) => b.is_active !== false);
  if (active.length === 0) return "";

  if (preferredBranchId) {
    const match = active.find((b) => norm(b.id) === norm(preferredBranchId));
    if (match) return match.id;
  }

  const branchWithWh = active.find(
    (b) => filterActiveWarehousesForBranch(warehouses, b.id, active).length > 0
  );
  if (branchWithWh) return branchWithWh.id;

  return active[0].id;
}
