export type ProductType = "raw_material" | "finished_product";
export type InputUnit = "KG" | "BAG";

export interface ProductCategory {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  product_type: ProductType;
  description: string | null;
  is_active: boolean;
  product_count?: number;
}

export interface ProductUnit {
  id: string;
  code: string;
  name: string;
  unit_type: "weight" | "package";
  base_factor_kg: string | null;
  is_system: boolean;
  is_active: boolean;
}

export interface ProductPackaging {
  id: string;
  product_id: string;
  label: string;
  kg_per_bag: string;
  is_default: boolean;
  is_active: boolean;
}

export interface InventoryProduct {
  id: string;
  category_id: string;
  category_name?: string;
  product_type: ProductType;
  sku: string;
  name: string;
  description: string | null;
  feed_type: string | null;
  default_unit_code: InputUnit;
  default_bag_weight_kg: string | null;
  min_stock_kg: string;
  max_stock_kg: string | null;
  reorder_level_kg: string;
  allow_loose_kg: boolean;
  is_active: boolean;
  packagings?: ProductPackaging[];
}

export interface Warehouse {
  id: string;
  branch_id: string;
  branch_name?: string;
  branch_code?: string;
  code: string;
  name: string;
  warehouse_type: "raw_material" | "finished_feed" | "packaging" | "general" | "quarantine";
  capacity_kg: string | null;
  address: string | null;
  is_active: boolean;
}

export interface InventoryBalance {
  id: string;
  branch_id: string;
  branch_name?: string;
  warehouse_id: string;
  warehouse_name?: string;
  product_id: string;
  product_name?: string;
  product_sku?: string;
  product_type?: ProductType;
  available_kg: string;
  loose_kg: string;
  packaged_kg: string;
  physical_bag_count: string;
  packaging_breakdown: Record<
    string,
    { label: string; kg_per_bag: string; bags: string; total_kg: string }
  >;
  equivalent_bags_by_packaging?: Array<{
    packaging_id: string;
    label: string;
    kg_per_bag: string;
    equivalent_bags: string;
  }>;
  in_transit_out_kg: string;
  reorder_level_kg?: string;
  is_low_stock?: boolean;
  weighted_avg_cost_per_kg: string | null;
  estimated_value: string | null;
}

export interface StockTransactionItem {
  id: string;
  product_id: string;
  product_name?: string;
  product_sku?: string;
  input_unit: InputUnit;
  input_quantity: string;
  packaging_id: string | null;
  packaging_label_snapshot: string | null;
  kg_per_bag_snapshot: string | null;
  bag_quantity: string | null;
  quantity_kg: string;
  signed_quantity_kg: string;
  balance_after_kg: string | null;
  unit_cost_per_kg: string | null;
  total_cost: string | null;
}

export interface StockTransaction {
  id: string;
  branch_id: string;
  branch_name?: string;
  warehouse_id: string;
  warehouse_name?: string;
  transaction_type: string;
  status: "draft" | "posted" | "reversed" | "cancelled";
  reference_number: string;
  transaction_date: string | null;
  supplier_reference: string | null;
  reason: string | null;
  notes: string | null;
  created_by_name?: string;
  items?: StockTransactionItem[];
}

export interface OpeningStockItem {
  id: string;
  branch_name?: string;
  warehouse_name?: string;
  product_name?: string;
  product_sku?: string;
  opening_date: string;
  reference_number: string;
  input_unit: InputUnit;
  input_quantity: string;
  kg_per_bag_snapshot: string | null;
  bag_quantity: string | null;
  opening_kg: string;
  unit_cost_per_kg: string | null;
  created_by_name?: string;
}

export interface StockAdjustment {
  id: string;
  branch_name?: string;
  warehouse_name?: string;
  product_name?: string;
  product_sku?: string;
  reference_number: string;
  adjustment_type: "increase" | "decrease";
  reason: string;
  notes: string | null;
  input_unit: InputUnit;
  input_quantity: string;
  bag_quantity: string | null;
  previous_stock_kg: string;
  adjustment_kg: string;
  new_stock_kg: string;
  status: "pending_approval" | "posted" | "reversed" | "rejected";
  created_by_name?: string;
  created_at: string | null;
}

export interface StockTransferItem {
  id: string;
  product_id: string;
  product_name?: string;
  product_sku?: string;
  input_unit: InputUnit;
  packaging_label_snapshot: string | null;
  kg_per_bag_snapshot: string | null;
  requested_quantity: string;
  requested_kg: string;
  dispatched_kg: string;
  dispatched_bags: string | null;
  received_kg: string;
  received_bags: string | null;
  damaged_kg: string;
  shortage_kg: string;
  in_transit_remaining_kg: string;
}

export interface StockTransfer {
  id: string;
  source_branch_id: string;
  source_branch_name?: string;
  source_warehouse_id: string;
  source_warehouse_name?: string;
  destination_branch_id: string;
  destination_branch_name?: string;
  destination_warehouse_id: string;
  destination_warehouse_name?: string;
  transfer_reference: string;
  status:
    | "draft"
    | "dispatched"
    | "in_transit"
    | "partially_received"
    | "received"
    | "cancelled";
  dispatch_date: string | null;
  received_date: string | null;
  notes: string | null;
  items?: StockTransferItem[];
}

export interface InventoryAlertItem {
  id: string;
  branch_name?: string;
  warehouse_name?: string;
  product_name?: string;
  product_sku?: string;
  alert_type: "low_stock" | "out_of_stock";
  status: "active" | "acknowledged" | "resolved";
  current_stock_kg: string;
  reorder_level_kg: string;
  shortage_kg: string;
  created_at: string | null;
}

export interface LedgerEntry {
  id: string;
  transaction_date: string | null;
  reference_number: string;
  transaction_type: string;
  product_name: string;
  product_sku: string;
  branch_name: string;
  warehouse_name: string;
  incoming_kg: string;
  outgoing_kg: string;
  signed_quantity_kg: string;
  running_balance_kg: string | null;
  input_unit: InputUnit;
  bag_quantity: string | null;
  packaging_label: string | null;
  kg_per_bag: string | null;
  responsible_user: string;
}
